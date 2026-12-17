"""PixLion 媒体加载 —— 上传路由 / 素材探测 / 带裁剪的解码。

设计要点：
  * 上传统一落到  input/pixlion_media/  下，前端用 /view?type=input 取预览，
    因此素材仍然是 ComfyUI 的普通输入文件，不会被"藏"在内存里。
  * 视频 / 音频的时间裁剪在**解码阶段**完成，不产生中间文件，
    也就不用 ffmpeg 命令行，纯 PyAV。
  * 视频统一重采样到 24fps（MiniMax H3 的时间基准），并限制解码分辨率，
    避免 1080p/15s 直接吃掉几个 GB 内存。
"""

from __future__ import annotations

import io
import os
import re
import secrets
import time
from pathlib import Path

import av
import numpy as np
import torch
from aiohttp import web
from PIL import Image

import folder_paths
from server import PromptServer

# ---------------------------------------------------------------- 常量

UPLOAD_SUBFOLDER = "pixlion_media"
FPS = 24.0
DEFAULT_SAMPLE_RATE = 32000
MAX_VIDEO_SECONDS = 15.0          # MiniMax H3 参考视频上限
MIN_VIDEO_SECONDS = 0.25

KIND_EXTENSIONS = {
    "image": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"},
    "video": {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"},
    "audio": {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"},
}

MAX_UPLOAD_MB = {"image": 40, "video": 800, "audio": 200}

KIND_CN = {"image": "图片", "video": "视频", "audio": "音频"}


# ---------------------------------------------------------------- 路径工具

def _input_root() -> Path:
    return Path(folder_paths.get_input_directory()).resolve()


def _upload_root() -> Path:
    root = (_input_root() / UPLOAD_SUBFOLDER).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_media(relative_name: str) -> Path:
    """把前端记录的相对路径安全地还原成绝对路径（限制在 input 目录内）。"""
    rel = str(relative_name or "").replace("\\", "/").strip().lstrip("/")
    if not rel:
        raise ValueError("素材缺少文件名。")
    candidate = (_input_root() / rel).resolve()
    if os.path.commonpath([str(_input_root()), str(candidate)]) != str(_input_root()):
        raise ValueError("素材路径越界：只允许读取 ComfyUI input 目录内的文件。")
    if not candidate.is_file():
        raise FileNotFoundError(f"素材已不存在：{rel}（可能被手动删除了，请重新上传）")
    return candidate


def kind_of(filename: str) -> str:
    ext = Path(str(filename)).suffix.lower()
    for kind, exts in KIND_EXTENSIONS.items():
        if ext in exts:
            return kind
    raise ValueError(f"不支持的素材格式：{ext or '未知后缀'}")


# ---------------------------------------------------------------- 探测

def probe_media(path: Path, kind: str) -> dict:
    info = {
        "kind": kind,
        "width": 0,
        "height": 0,
        "duration": 0.0,
        "fps": 0.0,
        "has_audio": False,
        "sample_rate": 0,
        "channels": 0,
    }
    if kind == "image":
        with Image.open(path) as image:
            info["width"], info["height"] = image.size
        return info

    with av.open(str(path)) as container:
        if kind == "video":
            if not container.streams.video:
                raise ValueError(f"文件里没有视频轨：{path.name}")
            stream = container.streams.video[0]
            info["width"] = int(stream.width or 0)
            info["height"] = int(stream.height or 0)
            info["fps"] = float(stream.average_rate) if stream.average_rate else 0.0
            info["has_audio"] = bool(container.streams.audio)
        else:
            if not container.streams.audio:
                raise ValueError(f"文件里没有音频轨：{path.name}")
            stream = container.streams.audio[0]
            info["has_audio"] = True
            info["sample_rate"] = int(stream.rate or 0)
            info["channels"] = int(stream.channels or 0)

        if container.duration is not None:
            info["duration"] = float(container.duration / av.time_base)
        elif stream.duration and stream.time_base:
            info["duration"] = float(stream.duration * stream.time_base)
    info["duration"] = round(info["duration"], 3)
    return info


# ---------------------------------------------------------------- 解码

def load_image(path: Path, max_edge: int | None = None) -> torch.Tensor:
    with Image.open(path) as image:
        image = image.convert("RGB")
        if max_edge and max(image.size) > max_edge:
            image.thumbnail((max_edge, max_edge), Image.LANCZOS)
        array = np.asarray(image, dtype=np.float32) / 255.0
    return torch.from_numpy(array).unsqueeze(0)


def load_video(
    path: Path,
    start: float = 0.0,
    end: float | None = None,
    fps: float = FPS,
    max_edge: int = 1280,
    max_seconds: float = MAX_VIDEO_SECONDS,
) -> torch.Tensor:
    """按 [start, end) 裁剪并重采样到 fps 网格，返回 [T, H, W, 3] float 张量。"""
    start = max(0.0, float(start or 0.0))
    stop = float(end) if end is not None else None
    if stop is not None:
        if stop <= start:
            raise ValueError("视频裁剪区间为空，请检查起点 / 终点。")
        stop = min(stop, start + max_seconds)

    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError(f"文件里没有视频轨：{path.name}")
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"

        width = int(stream.width or 0)
        height = int(stream.height or 0)
        scale = min(1.0, float(max_edge) / max(width, height)) if max_edge else 1.0
        target_w = max(2, int(round(width * scale / 2)) * 2)
        target_h = max(2, int(round(height * scale / 2)) * 2)

        if start > 0:
            try:
                container.seek(int(start * av.time_base), any_frame=False, backward=True)
            except Exception:
                pass

        samples: list[tuple[float, np.ndarray]] = []
        for frame in container.decode(stream):
            frame_time = frame.time
            if frame_time is None:
                continue
            frame_time = float(frame_time)
            if frame_time < start - 1e-6:
                continue
            if stop is not None and frame_time > stop + 1e-6:
                break
            samples.append(
                (frame_time, frame.reformat(width=target_w, height=target_h, format="rgb24").to_ndarray())
            )
            if frame_time >= start + max_seconds + 1.0:
                break

    if not samples:
        raise ValueError(f"裁剪区间内没有画面：{path.name}（{start:.2f}s 起）")

    # 重采样到固定 fps：为每个目标时刻挑最近的一帧
    times = [item[0] for item in samples]
    cursor = 0
    frames: list[np.ndarray] = []
    step = 1.0 / float(fps)
    target = times[0]
    limit = times[-1] + 1e-6
    while target <= limit and len(frames) < int(max_seconds * fps) + 2:
        while cursor + 1 < len(times) and abs(times[cursor + 1] - target) <= abs(times[cursor] - target):
            cursor += 1
        frames.append(samples[cursor][1])
        target += step

    if len(frames) < 5:
        raise ValueError(
            f"视频裁剪后不足 5 帧（约 {MIN_VIDEO_SECONDS:.2f}s），MiniMax H3 无法参考这段视频。"
        )

    array = np.stack(frames).astype(np.float32) / 255.0
    return torch.from_numpy(array)


def load_audio(
    path: Path,
    start: float = 0.0,
    end: float | None = None,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> dict:
    """按 [start, end) 裁剪音频，返回 ComfyUI AUDIO 字典 {waveform:[1,2,N], sample_rate}。"""
    start = max(0.0, float(start or 0.0))

    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError(f"文件里没有音频轨：{path.name}")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=sample_rate)
        chunks: list[np.ndarray] = []
        for frame in container.decode(stream):
            for converted in resampler.resample(frame):
                chunks.append(converted.to_ndarray().copy())
        for converted in resampler.resample(None):
            chunks.append(converted.to_ndarray().copy())

    if not chunks:
        raise ValueError(f"无法解码音频：{path.name}")

    wave = torch.from_numpy(np.concatenate(chunks, axis=-1)).float()
    total = wave.shape[-1]
    begin = int(round(start * sample_rate))
    finish = int(round(float(end) * sample_rate)) if end is not None else total
    begin = max(0, min(begin, total - 1))
    finish = max(begin + 1, min(finish, total))
    if finish - begin < int(0.05 * sample_rate):
        raise ValueError(f"音频裁剪区间过短：{path.name}")
    return {"waveform": wave[:, begin:finish].unsqueeze(0), "sample_rate": sample_rate}


def has_audio_stream(path: Path) -> bool:
    try:
        with av.open(str(path)) as container:
            return bool(container.streams.audio)
    except Exception:
        return False


# ---------------------------------------------------------------- 缩略图

def render_thumb(path: Path, kind: str, at: float = 0.0, size: int = 320) -> bytes | None:
    if kind == "image":
        with Image.open(path) as image:
            image = image.convert("RGB")
            image.thumbnail((size, size), Image.LANCZOS)
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=82)
            return buffer.getvalue()

    if kind == "video":
        with av.open(str(path)) as container:
            if not container.streams.video:
                return None
            stream = container.streams.video[0]
            try:
                container.seek(int(max(0.0, float(at)) * av.time_base), backward=True)
            except Exception:
                pass
            for frame in container.decode(stream):
                image = Image.fromarray(frame.to_ndarray(format="rgb24"))
                image.thumbnail((size, size), Image.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, "JPEG", quality=82)
                return buffer.getvalue()
    return None


# ---------------------------------------------------------------- HTTP 路由

def _safe_stem(name: str) -> str:
    stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", Path(name).stem).strip("._")
    return stem[:60] or "media"


async def pixlion_upload(request):
    reader = await request.multipart()
    field = await reader.next()
    while field is not None and field.name != "file":
        field = await reader.next()
    if field is None or not field.filename:
        return web.json_response({"error": "没有收到素材文件。"}, status=400)

    original_name = os.path.basename(field.filename)
    try:
        kind = kind_of(original_name)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)

    ext = Path(original_name).suffix.lower()
    stored_name = f"{int(time.time() * 1000)}_{secrets.token_hex(3)}_{_safe_stem(original_name)}{ext}"
    target = _upload_root() / stored_name
    limit = MAX_UPLOAD_MB[kind] * 1024 * 1024
    total = 0
    try:
        with target.open("wb") as output:
            while True:
                chunk = await field.read_chunk(size=1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError(f"单个{KIND_CN[kind]}不能超过 {MAX_UPLOAD_MB[kind]}MB。")
                output.write(chunk)
        if total == 0:
            raise ValueError("上传的是空文件。")
        info = probe_media(target, kind)
    except Exception as exc:  # noqa: BLE001
        target.unlink(missing_ok=True)
        return web.json_response({"error": str(exc)}, status=400)

    return web.json_response(
        {
            "file": f"{UPLOAD_SUBFOLDER}/{stored_name}",
            "name": original_name,
            "size": total,
            **info,
        }
    )


async def pixlion_thumb(request):
    relative = request.query.get("file", "")
    kind = request.query.get("kind", "")
    try:
        path = resolve_media(relative)
        kind = kind or kind_of(path.name)
        at = float(request.query.get("t", 0) or 0)
        payload = render_thumb(path, kind, at=at)
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": str(exc)}, status=404)
    if payload is None:
        return web.json_response({"error": "该素材没有可用缩略图。"}, status=404)
    return web.Response(body=payload, content_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


async def pixlion_probe(request):
    relative = request.query.get("file", "")
    try:
        path = resolve_media(relative)
        kind = kind_of(path.name)
        return web.json_response({"file": relative, **probe_media(path, kind)})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": str(exc)}, status=400)


def register_routes(server=None) -> bool:
    """把三条路由挂到 PromptServer 上。

    ComfyUI 加载 custom_nodes 时 PromptServer 已经实例化；
    少数场景（单元测试 / 静态扫描）拿不到 instance，此时静默跳过，
    不影响节点定义本身被注册。
    """
    server = server or getattr(PromptServer, "instance", None)
    if server is None or getattr(server, "routes", None) is None:
        return False
    routes = server.routes
    routes.post("/pixlion/media/upload")(pixlion_upload)
    routes.get("/pixlion/media/thumb")(pixlion_thumb)
    routes.get("/pixlion/media/probe")(pixlion_probe)
    return True


ROUTES_REGISTERED = register_routes()
