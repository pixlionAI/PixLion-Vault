"""PixLion 媒体节点（三个节点）。

  🦁 素材库            —— 上传 / 拖拽、裁剪时长，两种模式
                        输出：提示词(STRING) + 素材库(PIXLION_MEDIA)
  🦁 提示词            —— 吃素材库拿编号表，@ 引用素材，输出编译后的提示词(STRING)
  🦁 H3 生成条件       —— 接 clip / vae / audio_vae / 宽高帧数 + 素材库 + 提示词
                        输出：正向条件(CONDITIONING) + 音视频潜空间(LATENT)

为什么提示词要单独成节点：素材面板和提示词互相抢高度，提示词一长素材就看不见。
拆开后提示词可以随便拉大、随便摆，也能一稿多投。

链路只能是 DAG（litegraph 不允许成环）：

    素材库 ─┬──────────────────→ 生成条件(media)
            └→ 提示词(media) ───→ 生成条件(prompt)

所以提示词是「吃素材库、喂生成条件」，**不是**接回素材库的 prompt_text。

模式有三个，真正决定调哪个内置节点的是「素材怎么用」，不是按钮数量：

  图生视频   → MiniMaxH3ImageToVideo
               0 图 = 文生视频，1 图 = 首帧（多图只认首帧）；
               图片走 first_frame，不产生 <Picture> 标签。
  首尾帧     → MiniMaxH3ImageToVideo
               固定两个槽位：首帧 + 尾帧，各一张；
               图片走 first_frame / last_frame，不产生 <Picture> 标签。
  参考生视频 → MiniMaxH3ReferenceToVideo
               图 ≤9 / 视频 ≤3 / 音频 ≤3 全部带编号参与；数字人 = 本模式 + 1 图 + 1 音频。

素材本身是张量，通过自定义类型 PIXLION_MEDIA 用一个 socket 传递
（和 Impact Pack 的 PIPE 同一套路），不需要拉十几根线。
"""

from __future__ import annotations

import json
from pathlib import Path

from comfy_api.latest import io

from .media_io import (
    MAX_VIDEO_SECONDS,
    has_audio_stream,
    load_audio,
    load_image,
    load_video,
    resolve_media,
)
from .prompt_compile import (
    MENTION_RE,
    MODE_KEYFRAMES,
    MODE_OPTIONS,
    MODE_REFERENCE,
    compile_prompt,
    describe,
    is_keyframe_mode,
    mode_label,
    normalize_mode,
    pick_keyframes,
    tag_map,
)

MAX_IMAGES = 9
MAX_VIDEOS = 3
MAX_AUDIOS = 3

# 素材库：承载已解码好的参考张量与编译后的提示词
MediaPack = io.Custom("PIXLION_MEDIA")

PACK_VERSION = 3


# ---------------------------------------------------------------- 数据解析

def _to_float(value, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def parse_media_data(raw) -> list[dict]:
    """把前端存进 widget 的 JSON 归一化成干净的素材列表（保持顺序）。"""
    if isinstance(raw, list):
        data = raw
    elif isinstance(raw, dict):
        data = raw.get("items", [])
    else:
        text = str(raw or "").strip()
        if not text:
            return []
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"节点里的素材数据损坏（不是合法 JSON）：{exc}") from exc
        if isinstance(data, dict):
            data = data.get("items", [])

    if not isinstance(data, list):
        return []

    items: list[dict] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        kind = str(entry.get("kind") or "")
        file = str(entry.get("file") or "").strip()
        if kind not in ("image", "video", "audio") or not file:
            continue
        duration = _to_float(entry.get("duration"), 0.0)
        start = max(0.0, _to_float(entry.get("start"), 0.0))
        end = _to_float(entry.get("end"), 0.0) or duration or MAX_VIDEO_SECONDS
        if duration > 0:
            start = min(start, max(0.0, duration - 0.05))
            end = min(max(end, start + 0.05), duration)
        if kind == "image":  # 图片没有时间轴
            duration, start, end = 0.0, 0.0, 0.0
        has_audio = bool(entry.get("hasAudio"))
        if kind == "video" and "hasAudio" not in entry:
            try:
                has_audio = has_audio_stream(resolve_media(file))
            except Exception:
                has_audio = False
        items.append(
            {
                "id": str(entry.get("id") or f"m_{len(items)}"),
                "kind": kind,
                "file": file,
                "name": str(entry.get("name") or Path(file).name),
                "duration": duration,
                "start": start,
                "end": end,
                "keepAudio": bool(entry.get("keepAudio", True)) and kind == "video",
                "hasAudio": has_audio,
                # 图生模式的首尾帧角色：只有图片认 "first"/"last"，其它值一律当没指定
                "role": (str(entry.get("role")) if kind == "image" and entry.get("role") in ("first", "last") else ""),
                "width": int(_to_float(entry.get("width"), 0)),
                "height": int(_to_float(entry.get("height"), 0)),
            }
        )
    return items


def _check_limits(items: list[dict], mode: str = MODE_REFERENCE) -> None:
    """参考模式按素材类型卡上限；图生视频 / 首尾帧只认那一两张图，多余图片直接忽略、不拦截。"""
    if is_keyframe_mode(mode):
        return
    counts = {"image": 0, "video": 0, "audio": 0}
    for item in items:
        counts[item["kind"]] += 1
    limits = {"image": MAX_IMAGES, "video": MAX_VIDEOS, "audio": MAX_AUDIOS}
    labels = {"image": "参考图", "video": "参考视频", "audio": "参考音频"}
    for kind, count in counts.items():
        if count > limits[kind]:
            raise ValueError(
                f"MiniMax H3 最多支持 {limits[kind]} 个{labels[kind]}，当前有 {count} 个，请删掉多余的素材。"
            )


def build_references(items: list[dict], video_max_edge: int) -> dict:
    """按素材顺序解码出 MiniMaxH3ReferenceToVideo 需要的四组参考。"""
    ref_images: dict = {}
    ref_videos: dict = {}
    ref_video_audios: dict = {}
    ref_audios: dict = {}

    image_index = video_index = audio_index = 0
    for item in items:
        path = resolve_media(item["file"])
        kind = item["kind"]
        if kind == "image":
            ref_images[f"ref_image_{image_index}"] = load_image(path)
            image_index += 1
        elif kind == "video":
            frames = load_video(path, item["start"], item["end"], max_edge=video_max_edge)
            ref_videos[f"ref_video_{video_index}"] = frames
            if item["keepAudio"] and item["hasAudio"]:
                ref_video_audios[f"ref_video_audio_{video_index}"] = load_audio(
                    path, item["start"], item["end"]
                )
            video_index += 1
        else:
            ref_audios[f"ref_audio_{audio_index}"] = load_audio(path, item["start"], item["end"])
            audio_index += 1

    return {
        "ref_images": ref_images,
        "ref_videos": ref_videos,
        "ref_video_audios": ref_video_audios,
        "ref_audios": ref_audios,
    }


def build_keyframes(items: list[dict], mode: str = MODE_KEYFRAMES) -> dict:
    """图生视频 / 首尾帧：按 role 挑首帧 / 尾帧；图生视频只取首帧。

    一张都没手工标就回落成前两张（图生视频只取第一张）。
    """
    first_item, last_item = pick_keyframes(items, mode)
    return {
        "first_frame": load_image(resolve_media(first_item["file"])) if first_item else None,
        "last_frame": load_image(resolve_media(last_item["file"])) if last_item else None,
    }


# ---------------------------------------------------------------- 三库合并

_REF_GROUPS = ("ref_images", "ref_videos", "ref_video_audios", "ref_audios")


def _ref_index(name: str) -> int:
    """`ref_image_3` → 3；键名不合规就排到最后，避免排序时炸掉。"""
    try:
        return int(str(name).rsplit("_", 1)[1])
    except (IndexError, ValueError, TypeError):
        return 1 << 30


def _sorted_items(mapping: dict) -> list[tuple[str, object]]:
    return sorted((mapping or {}).items(), key=lambda kv: _ref_index(kv[0]))


def _pack(kind: str, items: list[dict], refs: dict, keyframes: dict, mode_key: str = "") -> dict:
    """单个库输出给下游的包：结构和大素材库一致，只是 items / refs 只含本类素材。"""
    counters = {"image": 0, "video": 0, "audio": 0}
    for item in items:
        counters[item["kind"]] = counters.get(item["kind"], 0) + 1
    return {
        "version": PACK_VERSION,
        "kind": kind,
        "mode": mode_key,
        "mode_label": mode_label(mode_key) if mode_key else "",
        "prompt": "",
        "prompt_source": "library",
        "legend": "",
        "counters": counters,
        "roles": [],
        "items": [
            {
                "id": item["id"],
                "name": item["name"],
                "kind": item["kind"],
                # 带上文件相对路径：包本身还是「已解好的张量」，但下游要重新取原图时
                # （比如「🦁 图片库转图像」在首尾帧模式下要把整库图片都给 Qwen）
                # 不用回头再问前端要一次清单
                "file": item.get("file", ""),
                "start": item["start"],
                "end": item["end"],
                "keepAudio": item.get("keepAudio", False),
                "hasAudio": item.get("hasAudio", False),
                "role": item.get("role", ""),
            }
            for item in items
        ],
        "refs": refs,
        "keyframes": keyframes,
    }


def merge_library_packs(*packs) -> dict:
    """把图片库 / 音频库 / 视频库（以及旧的单个素材库）合成一个完整包。

    refs 的键按出现顺序**重新编号**：两个同类型库接在一起也不会撞键；
    视频的原声跟着视频走（同一个旧键配同一对新键），不会错位到别的视频上。
    """
    usable = [p for p in packs if isinstance(p, dict) and p]
    if not usable:
        return {}

    mode_key = ""
    items: list[dict] = []
    keyframes: dict = {}
    refs: dict = {group: {} for group in _REF_GROUPS}

    for pack in usable:
        items.extend(pack.get("items") or [])
        if not mode_key and pack.get("mode"):
            mode_key = str(pack["mode"])
        source = pack.get("refs") or {}

        for _, tensor in _sorted_items(source.get("ref_images")):
            refs["ref_images"][f"ref_image_{len(refs['ref_images'])}"] = tensor

        audios = source.get("ref_video_audios") or {}
        for old_key, tensor in _sorted_items(source.get("ref_videos")):
            new_key = f"ref_video_{len(refs['ref_videos'])}"
            refs["ref_videos"][new_key] = tensor
            audio = audios.get(old_key)
            if audio is not None:
                refs["ref_video_audios"][new_key] = audio

        for _, tensor in _sorted_items(source.get("ref_audios")):
            refs["ref_audios"][f"ref_audio_{len(refs['ref_audios'])}"] = tensor

        for name, frame in (pack.get("keyframes") or {}).items():
            if frame is not None:
                keyframes[name] = frame

    counters = {"image": 0, "video": 0, "audio": 0}
    for item in items:
        kind = item.get("kind", "image")
        counters[kind] = counters.get(kind, 0) + 1

    resolved = mode_key or MODE_REFERENCE
    return {
        "version": PACK_VERSION,
        "mode": resolved,
        "mode_label": mode_label(resolved),
        "prompt": "",
        "prompt_source": "library",
        "legend": "",
        "counters": counters,
        "roles": [],
        "items": items,
        "refs": refs,
        "keyframes": keyframes,
    }


# ---------------------------------------------------------------- 节点 1：素材库

class PixLionMediaBox(io.ComfyNode):
    """上传/裁剪/@素材，产出素材库。"""

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionMediaBox",
            display_name="🦁 素材库",
            category="🦁 PixLion Vault/素材",
            description=(
                "在这里上传图片 / 视频 / 音频，拖区间裁剪时长。"
                "三种模式：「图生视频」1 张图当首帧（0 图 = 文生）；「首尾帧」固定两个槽位，"
                "首帧 + 尾帧各一张；「参考生视频」图 ≤9 / 视频 ≤3 / 音频 ≤3 全部按编号参与，"
                "数字人就是本模式 + 1 图 + 1 音频。"
                "输出两路：📝提示词 / 🗂️素材库。"
                "📝提示词是本节点内联提示词编译好的文本；🗂️素材库 是三类素材合一的完整包，"
                "一根线就够喂「🦁 提示词」和「🦁 H3 生成条件」。"
                "要按类分开接时，用独立的「🦁 图片库 / 音频库 / 视频库」节点。"
            ),
            search_aliases=["media box", "h3max", "pixlion_h3max", "pixlion_vault", "vault", "素材库", "媒体", "素材", "上传", "loader", "ref2v", "i2v"],
            inputs=[
                # 纯 socket（force_input），不占 widgets_values 的位置，
                # 所以插在最前面也不会让旧工作流的参数错位。
                io.String.Input("prompt_text", optional=True, default="", force_input=True,
                                tooltip="可选：接外部文本节点（PrimitiveStringMultiline / 文本拼接等）。"
                                        "接了就用它的文本编译，节点里的提示词框会变成只读；不接就用框里写的"),
                io.Combo.Input("mode", options=MODE_OPTIONS, default=MODE_OPTIONS[2],
                               tooltip="图生视频：1 张图当首帧；首尾帧：固定首/尾两个槽位；参考生视频：图、视频、音频全部带编号参与"),
                io.Int.Input("video_max_edge", default=1280, min=256, max=2048, step=64,
                             tooltip="参考视频解码的最长边上限，越大越清晰也越吃显存"),
                io.Boolean.Input("append_legend", default=False,
                                 tooltip="是否把「标签 = 文件名」的对照表追加到提示词末尾"),
                io.String.Input("prompt", multiline=True, default="",
                                tooltip="本地提示词，支持 @图1 / @视频1 / @视频1原声 / @音频1；接了 prompt_text 时以外部文本为准"),
                io.String.Input("media_data", multiline=True, default="[]",
                                tooltip="由节点界面自动维护的素材清单，无需手改"),
            ],
            outputs=[
                # 只留两路：🗂️素材库 是三类合一的完整包，一根线通吃；
                # 分类的 🖼️图片库 / 🎵音频库 / 🎬视频库 三路已删除（跟 🗂️素材库 完全重复，
                # 白占节点高度）。需要按类分开接时用独立的「🦁 图片库 / 音频库 / 视频库」节点。
                io.String.Output(display_name="📝提示词"),
                MediaPack.Output(display_name="🗂️素材库"),
            ],
        )

    @classmethod
    def execute(cls, video_max_edge=1280, append_legend=False, prompt="", media_data="[]",
                mode=MODE_OPTIONS[1], prompt_text="") -> io.NodeOutput:
        mode_key = normalize_mode(mode)
        items = parse_media_data(media_data)
        _check_limits(items, mode_key)

        # 接了外部文本节点就以它为准（节点里的提示词框前端会变只读，避免两处打架）
        external = str(prompt_text or "").strip()
        source = external or str(prompt or "")

        compiled, legend = compile_prompt(source, items, append_legend=append_legend, mode=mode_key)
        table = tag_map(items, mode_key)
        counters = table["counters"]

        # 按类型分组：三类素材各自解码、各自编号，最后合并成一路完整包。
        # 这样图生视频 / 首尾帧模式不会白解码视频和音频（只吃图片）。
        pooled: dict[str, list[dict]] = {"image": [], "video": [], "audio": []}
        for item in items:
            pooled[item["kind"]].append(item)

        def _library_pack(kind: str) -> dict:
            """合并前的一路：图片包带 keyframes，音视频包带各自的 refs，键都从 0 起编号。"""
            own = pooled[kind]
            if is_keyframe_mode(mode_key):
                if kind != "image":
                    # 图生视频 / 首尾帧只吃图片：视频 / 音频不解码，省掉一次白跑
                    return _pack(kind, [], {}, {}, mode_key)
                # 只解首帧（首尾帧再多解一张尾帧），不额外解一遍参考图
                return _pack(kind, own, {}, build_keyframes(own, mode_key), mode_key)
            own_refs = build_references(own, int(video_max_edge)) if own else {}
            return _pack(kind, own, own_refs, {}, mode_key)

        image_pack = _library_pack("image")
        audio_pack = _library_pack("audio")
        video_pack = _library_pack("video")

        # 完整素材库：把三路分类包合并（refs 按图片→视频→音频重新编号，
        # 视频原声跟着自己的视频走）。这是本节点唯一的素材出口。
        full = merge_library_packs(image_pack, audio_pack, video_pack)
        full["prompt"] = compiled
        full["prompt_source"] = "external" if external else "local"
        full["legend"] = legend
        full["roles"] = table["roles"]

        summary = describe(items, mode_key)
        return io.NodeOutput(
            compiled,
            full,
            ui={"compiled_prompt": [compiled], "summary": [summary], "legend": [legend],
                "mode": [mode_key], "prompt_source": ["external" if external else "local"]},
        )


# ---------------------------------------------------------------- 三个库节点

class _PixLionLibraryBase(io.ComfyNode):
    """按类型拆开的素材库：每个节点只收一类素材、只解码这一类。

    拆开的理由：一个节点同时管三类素材时，缩略图、裁剪条、提示词抢同一块高度；
    图片和音频分属不同流程时还得复制整份节点。拆开后各摆各的，按类型接线，缺哪类就不接。
    """

    KIND = "image"
    LIMIT = MAX_IMAGES

    @classmethod
    def _own_items(cls, media_data) -> list[dict]:
        items = [item for item in parse_media_data(media_data) if item["kind"] == cls.KIND]
        if len(items) > cls.LIMIT:
            label = {"image": "图片", "video": "视频", "audio": "音频"}.get(cls.KIND, cls.KIND)
            raise ValueError(
                f"这个{label}库最多 {cls.LIMIT} 个素材，当前有 {len(items)} 个，请删掉多余的再执行。"
            )
        return items

    @classmethod
    def execute(cls, media_data="[]", **kwargs) -> io.NodeOutput:
        items = cls._own_items(media_data)
        max_edge = int(kwargs.get("video_max_edge") or 1280)
        refs = build_references(items, max_edge) if items else {}
        pack = _pack(cls.KIND, items, refs, {})
        return io.NodeOutput(
            pack,
            ui={"summary": [describe(items, MODE_REFERENCE)], "count": [str(len(items))]},
        )


class PixLionImageLibrary(_PixLionLibraryBase):
    """图片库：只收图片；图生视频 / 首尾帧 / 参考生视频 三个模式在这里选。"""

    KIND = "image"
    LIMIT = MAX_IMAGES

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionImageLibrary",
            display_name="🦁 图片库",
            category="🦁 PixLion Vault/素材",
            description=(
                "只装图片，最多 9 张。三个模式："
                "「图生视频」只认 1 张（当首帧）；"
                "「首尾帧」顶部固定两个槽位，拖图进去替换首帧 / 尾帧；"
                "「参考生视频」本库的图按 @图N 编号全部参与。"
                "把输出的 图片库 接到「🦁 提示词」和「🦁 H3 生成条件」的图片库输入。"
            ),
            search_aliases=["image library", "图片库", "图库", "h3max", "pixlion_h3max", "素材"],
            inputs=[
                io.Combo.Input("mode", options=MODE_OPTIONS, default=MODE_OPTIONS[2],
                               tooltip="图生视频：1 张图当首帧；首尾帧：固定首/尾两个槽位；参考生视频：图片按编号全部参与"),
                io.String.Input("media_data", multiline=True, default="[]",
                                tooltip="由节点界面自动维护的图片清单，无需手改"),
            ],
            outputs=[
                MediaPack.Output(display_name="图片库"),
            ],
        )

    @classmethod
    def execute(cls, media_data="[]", mode=MODE_OPTIONS[1]) -> io.NodeOutput:
        items = cls._own_items(media_data)
        mode_key = normalize_mode(mode)

        if is_keyframe_mode(mode_key):
            keyframes = build_keyframes(items, mode_key) if items else {}
            refs: dict = {}
        else:
            keyframes = {}
            refs = build_references(items, 1280) if items else {}

        return io.NodeOutput(
            _pack("image", items, refs, keyframes, mode_key),
            ui={"summary": [describe(items, mode_key)], "mode": [mode_key],
                "count": [str(len(items))]},
        )


class PixLionAudioLibrary(_PixLionLibraryBase):
    """音频库：只收音频，最多 3 条。"""

    KIND = "audio"
    LIMIT = MAX_AUDIOS

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionAudioLibrary",
            display_name="🦁 音频库",
            category="🦁 PixLion Vault/素材",
            description=(
                "只装音频：上传 / 拖拽 / 裁剪区间，最多 3 条。"
                "参考生视频模式下按 @音频N 编号参与；数字人 = 图片库 1 张图 + 本库 1 条音频。"
                "把输出的 音频库 接到「🦁 提示词」和「🦁 H3 生成条件」的音频库输入。"
            ),
            search_aliases=["audio library", "音频库", "音色", "h3max", "pixlion_h3max", "素材"],
            inputs=[
                io.String.Input("media_data", multiline=True, default="[]",
                                tooltip="由节点界面自动维护的音频清单，无需手改"),
            ],
            outputs=[
                MediaPack.Output(display_name="音频库"),
            ],
        )


class PixLionVideoLibrary(_PixLionLibraryBase):
    """视频库：只收视频，最多 3 条；长边上限在这里调。"""

    KIND = "video"
    LIMIT = MAX_VIDEOS

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionVideoLibrary",
            display_name="🦁 视频库",
            category="🦁 PixLion Vault/素材",
            description=(
                "只装视频：上传 / 拖拽 / 裁剪区间，最多 3 条。"
                "参考生视频模式下按 @视频N 编号参与，可选用原声（@视频N原声）。"
                "长边上限控制解码分辨率，越大越清晰也越吃显存。"
                "把输出的 视频库 接到「🦁 提示词」和「🦁 H3 生成条件」的视频库输入。"
            ),
            search_aliases=["video library", "视频库", "h3max", "pixlion_h3max", "素材"],
            inputs=[
                io.Int.Input("video_max_edge", default=1280, min=256, max=2048, step=64,
                             tooltip="视频解码的最长边上限，越大越清晰也越吃显存"),
                io.String.Input("media_data", multiline=True, default="[]",
                                tooltip="由节点界面自动维护的视频清单，无需手改"),
            ],
            outputs=[
                MediaPack.Output(display_name="视频库"),
            ],
        )


# ---------------------------------------------------------------- 图片库 → IMAGE

def pack_image_tensors(pack) -> list:
    """从任意一个 PIXLION_MEDIA 包**按顺序**取出图片张量（每个都是 [1,H,W,3]）。

    兼容三种来源，接哪个都不会白跑：

      H3max 图片库 / 三合一：pack["refs"]["ref_images"]（ref_image_0、ref_image_1…）
      H3max 图生视频 / 首尾帧：pack["keyframes"]["first_frame"] / ["last_frame"]
      Pro-H3 素材库（同名类型的另一套结构）：pack["images"] = [张量, …]

    refs 里的张量是上游已经解好的，这里只做搬运，不重新读文件、不重复解码。
    """
    if not isinstance(pack, dict) or not pack:
        return []

    # Pro-H3 那套：images 直接就是张量列表
    direct = pack.get("images")
    if isinstance(direct, (list, tuple)):
        return [tensor for tensor in direct if tensor is not None]

    refs = pack.get("refs") or {}
    images = [tensor for _, tensor in _sorted_items(refs.get("ref_images")) if tensor is not None]
    if images:
        return images

    # 图生视频 / 首尾帧：包里只解了首帧（+ 尾帧），参考图一个都没解。
    # 这时按 items 里的文件路径把整库图片都读出来 —— 「图片库转图像」只认库里有什么，
    # 不该因为上游模式不同就只剩一张。
    files = [item for item in (pack.get("items") or [])
             if item.get("kind") == "image" and item.get("file")]
    if files:
        return [load_image(resolve_media(item["file"])) for item in files]

    frames = pack.get("keyframes") or {}
    for name in ("first_frame", "last_frame"):
        if frames.get(name) is not None:
            images.append(frames[name])
    return images


class PixLionImagesToImage(io.ComfyNode):
    """把图片库里的图片按顺序拆成 9 个 IMAGE 输出。

    为什么必须拆：Qwen Image 文本编码的「参考图」输入本身是 IMAGE（张量），
    而图片库输出的是 PIXLION_MEDIA 素材包，两种类型接不上；
    就算转成一个批次喂进一个口，Qwen 内部是 `image[:1]`，只认每个口的第一张，
    所以要像「加载图像」那样一张一口，才真正是 9 张参考图。
    """

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionImagesToImage",
            display_name="🦁 图片库转图像",
            category="🦁 PixLion Vault/素材",
            description=(
                "把「🦁 图片库」或「🦁 素材库」里的图片按顺序拆成 9 个 IMAGE 输出，"
                "直接接 Qwen Image 文本编码节点的 参考图 1…9（也能接任何吃 IMAGE 的节点）。"
                "每口只出一张；库里没有的位置输出空，下游会跳过，不用凑满。"
            ),
            search_aliases=["images to image", "图片库转图像", "参考图", "qwen", "image", "pixlion"],
            inputs=[
                MediaPack.Input("media", optional=True,
                                tooltip="接「🦁 图片库」的 图片库 输出，或「🦁 素材库」的 🗂️素材库 输出；只取其中的图片"),
            ],
            outputs=[io.Image.Output(display_name=f"参考图{i}") for i in range(1, MAX_IMAGES + 1)],
        )

    @classmethod
    def execute(cls, media=None, **kwargs) -> io.NodeOutput:
        images = pack_image_tensors(media)
        if len(images) > MAX_IMAGES:
            images = images[:MAX_IMAGES]
        return io.NodeOutput(*[images[i] if i < len(images) else None for i in range(MAX_IMAGES)])


# ---------------------------------------------------------------- 节点 2：提示词

class PixLionPrompt(io.ComfyNode):
    """单独的提示词节点：吃素材库拿编号表，输出编译好的 STRING。

    拆出来的原因：提示词往往要写很长，和素材面板挤在一个框里互相抢高度；
    独立成节点后可以随便摆、随便拉大，也能一稿多投（同一个提示词喂多个条件节点）。

    只能单向吃素材库（media 输入），**不能**把输出接回素材库的 prompt_text ——
    素材库 -> 提示词 -> 素材库会成环，litegraph 会直接拒绝连线。
    """

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionPrompt",
            display_name="🦁 提示词（@素材）",
            category="🦁 PixLion Vault/素材",
            description=(
                "写提示词，用 @ 引用素材库里的图片 / 视频 / 音频（@ 菜单带缩略图）。"
                "素材库接到 media 输入后，这里才知道 @图1 对应哪张图、怎么编号。"
                "输出的 提示词 接到「🦁 H3 生成条件」的 prompt 输入。"
            ),
            search_aliases=["prompt", "h3max", "pixlion_h3max", "提示词", "文案", "prompt text"],
            inputs=[
                MediaPack.Input("media", optional=True,
                                tooltip="接「🦁 素材库」节点的 🗂️素材库 输出（三类合一，一根线通吃）；也可以分别接图片库 / 音频库 / 视频库"),
                MediaPack.Input("🖼️图片库", optional=True,
                                tooltip="接「🦁 图片库」的 图片库 输出"),
                MediaPack.Input("🎵音频库", optional=True,
                                tooltip="接「🦁 音频库」的 音频库 输出"),
                MediaPack.Input("🎬视频库", optional=True,
                                tooltip="接「🦁 视频库」的 视频库 输出"),
                io.Boolean.Input("append_legend", default=False,
                                 tooltip="是否把「标签 = 文件名」的对照表追加到提示词末尾"),
                io.String.Input("prompt", multiline=True, default="",
                                tooltip="提示词正文，支持 @图1 / @视频1 / @视频1原声 / @音频1"),
            ],
            outputs=[
                io.String.Output(display_name="提示词"),
            ],
        )

    @classmethod
    def execute(cls, prompt="", append_legend=False, media=None, **kwargs) -> io.NodeOutput:
        # 图片库 / 音频库 / 视频库三路一起合并；旧的单个素材库接在 media 上也能用
        pack = merge_library_packs(
            media,
            kwargs.get("🖼️图片库"),
            kwargs.get("🎵音频库"),
            kwargs.get("🎬视频库"),
        )
        items = pack.get("items") or []
        mode_key = normalize_mode(pack.get("mode"))

        source = str(prompt or "")
        if not pack:
            # 一个库都没接：不能用 @（编号无从谈起），纯文本照常输出
            if MENTION_RE.search(source):
                raise ValueError(
                    "提示词里用了 @ 引用，但这个节点没接图片库 / 音频库 / 视频库："
                    "请至少把「🦁 图片库」的 图片库 输出接到本节点对应的输入。"
                )
            compiled = source.strip() or "生成一段自然连贯的视频。"
            legend = ""
        else:
            compiled, legend = compile_prompt(
                source, items, append_legend=append_legend, mode=mode_key
            )

        return io.NodeOutput(
            compiled,
            ui={
                "compiled_prompt": [compiled],
                "summary": [describe(items, mode_key)],
                "legend": [legend],
                "mode": [mode_key],
                "connected": ["1" if pack else "0"],
            },
        )


# ---------------------------------------------------------------- 节点 3：生成条件

class PixLionMediaRefToVideo(io.ComfyNode):
    """吃素材库 + 模型，按模式产出 H3 条件。类名保留，避免旧工作流断线。"""

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PixLionMediaRefToVideo",
            display_name="🦁 H3 生成条件（吃素材库）",
            category="🦁 PixLion Vault/H3",
            description=(
                "把「素材库」的内容 + clip/vae/宽高帧数 转换成 MiniMax H3 的正向条件与音视频潜空间。"
                "素材库选了「图生视频」或「首尾帧」时走内置 MiniMaxH3ImageToVideo（需要 vae）；"
                "选了「参考生视频」时走内置 MiniMaxH3ReferenceToVideo。"
                "提示词优先用接进来的 prompt（来自「🦁 提示词」节点），没接就用素材库里内联的那份。"
            ),
            search_aliases=["h3max", "pixlion_h3max", "ref2v", "i2v", "生成条件", "参考条件", "minimax 参考", "conditioning"],
            inputs=[
                # 纯 socket（force_input），不占 widgets_values 的位置
                io.String.Input("prompt", optional=True, default="", force_input=True,
                                tooltip="可选：接「🦁 提示词」节点的输出。接了就用它编译，"
                                        "不接就用素材库里内联的提示词"),
                io.Clip.Input("clip", tooltip="MiniMax H3 文本编码器（Qwen3VL 32B H3 CLIP）"),
                io.Vae.Input("vae", optional=True,
                             tooltip="视频 VAE。参考模式不接时参考图/视频只参与文本编码；图生模式必须接（首尾帧要编码成 latent）"),
                io.Vae.Input("audio_vae", optional=True, tooltip="音频 VAE；不接时参考音频只参与文本编码"),
                io.Int.Input("width", default=1344, min=32, max=16384, step=32),
                io.Int.Input("height", default=768, min=32, max=16384, step=32),
                io.Int.Input("length", default=124, min=5, max=3600, step=17,
                             tooltip="帧数 @24fps，会向上对齐到 17k+5（124 ≈ 5s）"),
                io.Combo.Input("ref_image_size", options=["match", "max"], default="match",
                               tooltip="仅参考生视频模式生效：参考图尺寸策略"),
                MediaPack.Input("media", optional=True, tooltip="接「🦁 素材库」节点的 🗂️素材库 输出（三类合一）；也可以分别接图片库 / 音频库 / 视频库"),
                MediaPack.Input("🖼️图片库", optional=True,
                                tooltip="接「🦁 图片库」的 图片库 输出（图生模式下提供首帧 / 尾帧）"),
                MediaPack.Input("🎵音频库", optional=True,
                                tooltip="接「🦁 音频库」的 音频库 输出"),
                MediaPack.Input("🎬视频库", optional=True,
                                tooltip="接「🦁 视频库」的 视频库 输出"),
            ],
            outputs=[
                io.Conditioning.Output(display_name="正向条件"),
                io.Latent.Output(display_name="音视频潜空间"),
                io.String.Output(display_name="编译提示词"),
            ],
        )

    @classmethod
    def execute(cls, clip, width, height, length, ref_image_size="match",
                vae=None, audio_vae=None, media=None, prompt="", **kwargs) -> io.NodeOutput:
        # 三个库合并成一个完整包；旧工作流的单个素材库接在 media 上继续可用
        pack = merge_library_packs(
            media,
            kwargs.get("🖼️图片库"),
            kwargs.get("🎵音频库"),
            kwargs.get("🎬视频库"),
        )
        if not pack:
            raise ValueError(
                "没有接任何素材库：请把「🦁 图片库」/「🦁 音频库」/「🦁 视频库」的输出"
                "分别接到本节点对应的输入（图生模式至少要接图片库）。"
            )
        media = pack

        mode_key = normalize_mode(media.get("mode"))
        # 接了「🦁 提示词」节点就以它为准；没接就用素材库里内联的（旧工作流）
        external = str(prompt or "").strip()
        prompt_text = external or str(media.get("prompt") or "")
        counters = media.get("counters") or {"image": 0, "video": 0, "audio": 0}

        if is_keyframe_mode(mode_key):
            result = cls._image_mode(clip, vae, prompt_text, width, height, length, media)
            summary = (
                f"{mode_label(mode_key)} · {describe_counters(counters)}"
                f"｜{int(width)}x{int(height)}｜{int(length)}帧"
            )
        else:
            result = cls._reference_mode(
                clip, prompt_text, width, height, length, ref_image_size, vae, audio_vae, media
            )
            summary = (
                f"参考生视频 · {describe_counters(counters)}"
                f"｜{int(width)}x{int(height)}｜{int(length)}帧"
            )

        return io.NodeOutput(
            result[0],
            result[1],
            prompt_text,
            ui={"compiled_prompt": [prompt_text], "summary": [summary], "mode": [mode_key],
                "prompt_source": ["external" if external else "local"]},
        )

    # ------------------------------------------------------------ 两种模式

    @staticmethod
    def _image_mode(clip, vae, prompt, width, height, length, media):
        try:
            from comfy_extras.nodes_minimax_h3 import MiniMaxH3ImageToVideo
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "当前 ComfyUI 没有内置 MiniMaxH3ImageToVideo（需要 v0.44+），无法走图生视频 / 首尾帧模式。"
            ) from exc

        if vae is None:
            raise ValueError(
                "图生视频 / 首尾帧模式必须给 vae（首帧、尾帧都要编码成 latent）。"
                "不想接 vae 就把素材库模式改成「参考生视频」。"
            )

        keyframes = media.get("keyframes") or {}
        first_frame = keyframes.get("first_frame")
        last_frame = keyframes.get("last_frame")

        result = MiniMaxH3ImageToVideo.execute(
            clip=clip,
            vae=vae,
            prompt=prompt,
            width=int(width),
            height=int(height),
            length=int(length),
            first_frame=first_frame,
            last_frame=last_frame,
        )
        return result.result[0], result.result[1]

    @staticmethod
    def _reference_mode(clip, prompt, width, height, length, ref_image_size,
                        vae, audio_vae, media):
        try:
            from comfy_extras.nodes_minimax_h3 import MiniMaxH3ReferenceToVideo
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "当前 ComfyUI 没有内置 MiniMaxH3ReferenceToVideo（需要 v0.44+），无法生成参考条件。"
            ) from exc

        refs = media.get("refs") or {}

        result = MiniMaxH3ReferenceToVideo.execute(
            clip=clip,
            prompt=prompt,
            width=int(width),
            height=int(height),
            length=int(length),
            ref_image_size=ref_image_size,
            vae=vae,
            audio_vae=audio_vae,
            **refs,
        )
        return result.result[0], result.result[1]


def describe_counters(counters: dict) -> str:
    parts = []
    for kind, label in (("image", "图"), ("video", "视频"), ("audio", "音频")):
        count = counters.get(kind) or 0
        if count:
            parts.append(f"{count}{label}")
    return "·".join(parts) if parts else "无素材"
