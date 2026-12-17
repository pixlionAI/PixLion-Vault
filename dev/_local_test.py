"""本地联调脚本（不属于插件本体，用于在无 ComfyUI 前端的情况下验证后端）。

用法（必须用整合包自带 python，系统 python 没有 torch）：
    D:/AI/ComfyUI-Pro2.3/python/python.exe _local_test.py
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

_COMFY_CANDIDATES = [
    r"D:/AI/ComfyUI-Pro2.3/ComfyUI",
    r"D:/AI/ComfyUI-Pro2026/ComfyUI",
    r"D:/AI/ComfyUI-Pro/ComfyUI",
]
COMFY_ROOT = next((p for p in _COMFY_CANDIDATES if Path(p).is_dir()), _COMFY_CANDIDATES[0])
PKG_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, COMFY_ROOT)
os.chdir(COMFY_ROOT)

# --------------------------------------------------------------- 造测试素材
import av
import numpy as np


def make_video(path: Path, seconds=4.0, size=(320, 240), fps=30, with_audio=True):
    container = av.open(str(path), "w")
    vstream = container.add_stream("libx264", rate=fps)
    vstream.width, vstream.height = size
    vstream.pix_fmt = "yuv420p"
    astream = None
    if with_audio:
        astream = container.add_stream("aac", rate=44100)
        astream.layout = "stereo"

    frames = int(seconds * fps)
    for i in range(frames):
        img = np.zeros((size[1], size[0], 3), dtype=np.uint8)
        img[:, :, 0] = int(255 * i / frames)
        frame = av.VideoFrame.from_ndarray(img, format="rgb24")
        for packet in vstream.encode(frame):
            container.mux(packet)
    for packet in vstream.encode():
        container.mux(packet)

    if astream is not None:
        sr = 44100
        samples = int(seconds * sr)
        t = np.arange(samples) / sr
        wave = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        stereo = np.stack([wave, wave])
        audio_frame = av.AudioFrame.from_ndarray(stereo, format="fltp", layout="stereo")
        audio_frame.sample_rate = sr
        for packet in astream.encode(audio_frame):
            container.mux(packet)
        for packet in astream.encode():
            container.mux(packet)
    container.close()


def make_audio(path: Path, seconds=3.0, sr=44100):
    container = av.open(str(path), "w")
    stream = container.add_stream("pcm_s16le", rate=sr)
    stream.layout = "stereo"
    samples = int(seconds * sr)
    t = np.arange(samples) / sr
    wave = (0.25 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    frame = av.AudioFrame.from_ndarray(np.stack([wave, wave]), format="fltp", layout="stereo")
    frame.sample_rate = sr
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode():
        container.mux(packet)
    container.close()


def make_image(path: Path, size=(640, 480)):
    from PIL import Image

    Image.fromarray(np.full((size[1], size[0], 3), 120, dtype=np.uint8)).save(path)


# --------------------------------------------------------------- 加载插件包
# 真实 ComfyUI 里 PromptServer 已实例化；这里补一个假的，顺便验证路由注册
import server  # noqa: E402
from aiohttp import web as _web  # noqa: E402

if getattr(server.PromptServer, "instance", None) is None:

    class _FakeServer:
        def __init__(self):
            self.routes = _web.RouteTableDef()

    server.PromptServer.instance = _FakeServer()

spec = importlib.util.spec_from_file_location(
    "pixlion_medialoader", PKG_DIR / "__init__.py", submodule_search_locations=[str(PKG_DIR)]
)
pkg = importlib.util.module_from_spec(spec)
sys.modules["pixlion_medialoader"] = pkg
spec.loader.exec_module(pkg)

media_io = importlib.import_module("pixlion_medialoader.media_io")
nodes_mod = importlib.import_module("pixlion_medialoader.nodes")

import folder_paths  # noqa: E402

input_dir = Path(folder_paths.get_input_directory())
work = input_dir / media_io.UPLOAD_SUBFOLDER / "_selftest"
work.mkdir(parents=True, exist_ok=True)
video_path = work / "test_clip.mp4"
audio_path = work / "test_voice.wav"
image_path = work / "test_img.png"
if not video_path.exists():
    make_video(video_path)
if not audio_path.exists():
    make_audio(audio_path)
if not image_path.exists():
    make_image(image_path)

print("== probe ==")
print("video", media_io.probe_media(video_path, "video"))
print("audio", media_io.probe_media(audio_path, "audio"))
print("image", media_io.probe_media(image_path, "image"))

print("== load ==")
vid = media_io.load_video(video_path, 1.0, 3.0)
print("video trim 1-3s ->", tuple(vid.shape), vid.dtype, float(vid.min()), float(vid.max()))
aud = media_io.load_audio(audio_path, 0.5, 2.0)
print("audio trim 0.5-2s ->", tuple(aud["waveform"].shape), aud["sample_rate"])
aud_v = media_io.load_audio(video_path, 0.0, 1.5)
print("video soundtrack trim ->", tuple(aud_v["waveform"].shape))
img = media_io.load_image(image_path)
print("image ->", tuple(img.shape))
thumb = media_io.render_thumb(video_path, "video", 0.5)
print("thumb bytes", len(thumb or b""))
print("has_audio_stream", media_io.has_audio_stream(video_path), media_io.has_audio_stream(image_path))

print("== parse media_data ==")
raw = (
    '[{"id":"i1","kind":"image","file":"pixlion_media/_selftest/test_img.png","name":"test_img.png"},'
    '{"id":"v1","kind":"video","file":"pixlion_media/_selftest/test_clip.mp4","name":"test_clip.mp4",'
    '"duration":4.0,"start":1.0,"end":3.0,"hasAudio":true,"keepAudio":true},'
    '{"id":"a1","kind":"audio","file":"pixlion_media/_selftest/test_voice.wav","name":"test_voice.wav",'
    '"duration":3.0,"start":0.5,"end":2.0}]'
)
items = nodes_mod.parse_media_data(raw)
print("items", [(i["id"], i["kind"], i["start"], i["end"]) for i in items])
refs = nodes_mod.build_references(items, 1280)
print("refs", {k: list(v) for k, v in refs.items()})
print("  images", [tuple(t.shape) for t in refs["ref_images"].values()])
print("  videos", [tuple(t.shape) for t in refs["ref_videos"].values()])
print("  video_audios", [tuple(a["waveform"].shape) for a in refs["ref_video_audios"].values()])
print("  audios", [tuple(a["waveform"].shape) for a in refs["ref_audios"].values()])

print("== execute 走线（用假的内置节点） ==")
fake_module = types.ModuleType("comfy_extras.nodes_minimax_h3")
captured = {}


class FakeRef(types.SimpleNamespace):
    @classmethod
    def execute(cls, **kwargs):
        captured["ref"] = kwargs
        from comfy_api.latest import io

        return io.NodeOutput("COND", "LATENT")


class FakeI2V(types.SimpleNamespace):
    @classmethod
    def execute(cls, **kwargs):
        captured["i2v"] = kwargs
        from comfy_api.latest import io

        return io.NodeOutput("COND-I2V", "LATENT-I2V")


fake_module.MiniMaxH3ReferenceToVideo = FakeRef
fake_module.MiniMaxH3ImageToVideo = FakeI2V
sys.modules["comfy_extras.nodes_minimax_h3"] = fake_module

# ------------------------------------------------ 参考生视频（默认模式）
print("\n-- 参考生视频 --")
prompt = "参考 @图1 的女孩，动作参考 @视频1，环境声用 @视频1原声，音色用 @音频2"
box = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt=prompt, media_data=raw, mode="参考生视频"
)
compiled_prompt, pack = box.args
print("box 输出:", type(pack).__name__, "| 模式:", pack["mode"], "| 提示词:", compiled_prompt)
print("  pack keys:", sorted(pack))
print("  counters:", pack["counters"], "| roles:", pack["roles"])
print("  refs:", {k: list(v) for k, v in pack["refs"].items()})
print("  keyframes:", pack["keyframes"])
print("  ui:", box.ui)

# ------------------------------------------------ 提示词节点（独立成节点）
print("\n-- 提示词节点：吃素材库，输出编译结果 --")
pnode = nodes_mod.PixLionPrompt.execute(prompt=prompt, append_legend=False, media=pack)
compiled_by_prompt_node = pnode.args[0]
print("  输出:", repr(compiled_by_prompt_node))
print("  ui:", pnode.ui)
assert compiled_by_prompt_node == compiled_prompt, "提示词节点与素材库的编译结果不一致"
assert "<Picture 1>" in compiled_by_prompt_node and "<Video 1>" in compiled_by_prompt_node
assert "<Audio 2>" in compiled_by_prompt_node, "视频原声应占 Audio 1，独立音频是 Audio 2"

print("\n-- 提示词节点：没接素材库也能写纯文本 --")
plain = nodes_mod.PixLionPrompt.execute(prompt="一只猫在窗台上打盹", append_legend=False, media=None)
print("  输出:", repr(plain.args[0]))
assert plain.args[0] == "一只猫在窗台上打盹"

print("\n-- 提示词节点：没接素材库却用了 @ 应报错 --")
try:
    nodes_mod.PixLionPrompt.execute(prompt="参考 @图1 的女孩", append_legend=False, media=None)
except ValueError as exc:
    print("OK 拦截：", exc)

print("\n-- 提示词节点：图生模式下 @图1 编译成「首帧」 --")
img_pack = {
    "mode": "image",
    "items": [
        {"id": "i1", "kind": "image", "name": "a.png"},
        {"id": "i2", "kind": "image", "name": "b.png"},
    ],
    "counters": {"image": 2, "video": 0, "audio": 0},
    "roles": {"i1": "首帧", "i2": "尾帧"},
}
imgp = nodes_mod.PixLionPrompt.execute(prompt="@图1 的女孩走向 @图2 的门", media=img_pack)
print("  输出:", repr(imgp.args[0]))
assert imgp.args[0] == "首帧的女孩走向 尾帧的门"

out = nodes_mod.PixLionMediaRefToVideo.execute(
    clip="CLIP", width=1344, height=768, length=124,
    ref_image_size="match", vae="VAE", audio_vae="AVAE", media=pack,
)
print("ref 节点输出:", out.args)
print("  走了 ReferenceToVideo 分支:", "ref" in captured and "i2v" not in captured)
print("  传给内置节点的 prompt =", captured["ref"]["prompt"])
print("  ref keys:", {k: list(v) for k, v in captured["ref"].items() if isinstance(v, dict)})
print("  ui:", out.ui)

print("\n-- 生成条件：接了提示词节点就以它为准 --")
captured.clear()
out_ext = nodes_mod.PixLionMediaRefToVideo.execute(
    clip="CLIP", width=1344, height=768, length=124,
    ref_image_size="match", vae="VAE", audio_vae="AVAE", media=pack,
    prompt="外部提示词 <Picture 1> 的女孩慢慢回头",
)
print("  传给内置节点的 prompt =", captured["ref"]["prompt"])
print("  prompt_source:", out_ext.ui["prompt_source"])
assert captured["ref"]["prompt"].startswith("外部提示词")
assert out_ext.ui["prompt_source"] == ["external"]

# ------------------------------------------------ 图生 / 首尾帧：2 图
print("\n-- 图生 / 首尾帧：2 图（视频/音频应被忽略） --")
captured.clear()
raw2 = __import__("json").dumps(
    [
        {"id": "i1", "kind": "image", "file": "pixlion_media/_selftest/test_img.png", "name": "a.png"},
        {"id": "i2", "kind": "image", "file": "pixlion_media/_selftest/test_img.png", "name": "b.png"},
        {
            "id": "v1", "kind": "video", "file": "pixlion_media/_selftest/test_clip.mp4",
            "name": "test_clip.mp4", "duration": 4.0, "start": 0.0, "end": 2.0, "hasAudio": True,
        },
    ]
)
prompt2 = "@图1 的女孩走向 @图2 的门"
box2 = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt=prompt2, media_data=raw2, mode="图生 / 首尾帧"
)
compiled2, pack2 = box2.args
print("模式:", pack2["mode"], "| 提示词已移除 @图N:", repr(compiled2))
print("  counters:", pack2["counters"], "| roles:", pack2["roles"])
print("  keyframes:", {k: (None if v is None else tuple(v.shape)) for k, v in pack2["keyframes"].items()})
print("  refs（应为空）:", pack2["refs"])

out2 = nodes_mod.PixLionMediaRefToVideo.execute(
    clip="CLIP", width=1344, height=768, length=124, vae="VAE", audio_vae="AVAE", media=pack2,
)
print("i2v 节点输出:", out2.args)
print("  走了 ImageToVideo 分支:", "i2v" in captured and "ref" not in captured)
print("  first_frame:", None if captured["i2v"]["first_frame"] is None else tuple(captured["i2v"]["first_frame"].shape))
print("  last_frame :", None if captured["i2v"]["last_frame"] is None else tuple(captured["i2v"]["last_frame"].shape))
print("  传给内置节点的 prompt =", captured["i2v"]["prompt"])
print("  ui:", out2.ui)

# ------------------------------------------------ 图生模式：1 图 / 0 图
print("\n-- 图生 / 首尾帧：1 图（只有首帧） --")
one = __import__("json").dumps(
    [{"id": "i1", "kind": "image", "file": "pixlion_media/_selftest/test_img.png", "name": "a.png"}]
)
captured.clear()
box3 = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="女孩转身", media_data=one, mode="图生 / 首尾帧"
)
compiled3, pack3 = box3.args
nodes_mod.PixLionMediaRefToVideo.execute(
    clip="C", width=1344, height=768, length=124, vae="VAE", media=pack3
)
print("  counters:", pack3["counters"], "| prompt:", repr(compiled3))
print("  first_frame:", tuple(captured["i2v"]["first_frame"].shape), "| last_frame:", captured["i2v"]["last_frame"])
print("  summary:", box3.ui["summary"])

print("\n-- 图生 / 首尾帧：0 图（= 文生视频） --")
captured.clear()
box4 = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="", media_data="[]", mode="图生 / 首尾帧"
)
compiled4, pack4 = box4.args
nodes_mod.PixLionMediaRefToVideo.execute(
    clip="C", width=1344, height=768, length=124, vae="VAE", media=pack4
)
print("  prompt 兜底:", repr(compiled4), "| summary:", box4.ui["summary"])
print("  first/last:", captured["i2v"]["first_frame"], captured["i2v"]["last_frame"])

# ------------------------------------------------ 首尾帧角色切换
print("\n-- 图生模式：只给第 3 张标尾帧（不指定首帧） --")
json_mod = __import__("json")
IMG = "pixlion_media/_selftest/test_img.png"
only_last = json_mod.dumps([
    {"id": "i1", "kind": "image", "file": IMG, "name": "a.png"},
    {"id": "i2", "kind": "image", "file": IMG, "name": "b.png"},
    {"id": "i3", "kind": "image", "file": IMG, "name": "c.png", "role": "last"},
])
captured.clear()
boxL = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="@图1 的女孩回头", media_data=only_last, mode="图生 / 首尾帧"
)
compiledL, packL = boxL.args
print("  counters:", packL["counters"], "| compiled:", repr(compiledL), "| summary:", boxL.ui["summary"])
assert packL["keyframes"]["first_frame"] is None, "只标了尾帧，首帧不该有"
assert packL["keyframes"]["last_frame"] is not None, "尾帧没走通"
assert packL["counters"]["image"] == 1, "只标了尾帧却算出不止一张"
assert compiledL.startswith("尾帧"), f"@图1 应编译成「尾帧」，实际 {compiledL!r}"

print("\n-- 图生模式：首帧标在第 3 张、尾帧标在第 1 张（按角色排，不按列表顺序） --")
swapped = json_mod.dumps([
    {"id": "i1", "kind": "image", "file": IMG, "name": "a.png", "role": "last"},
    {"id": "i2", "kind": "image", "file": IMG, "name": "b.png"},
    {"id": "i3", "kind": "image", "file": IMG, "name": "c.png", "role": "first"},
])
captured.clear()
boxS = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="@图1 走向 @图2 的门", media_data=swapped, mode="图生 / 首尾帧"
)
compiledS, packS = boxS.args
print("  compiled:", repr(compiledS), "| counters:", packS["counters"])
assert compiledS == "首帧走向 尾帧的门", f"角色顺序没生效: {compiledS!r}"
# @图1 必须是首帧那张（i3），@图2 是尾帧那张（i1）
assert packS["roles"]["i3"] == "首帧" and packS["roles"]["i1"] == "尾帧", packS["roles"]

print("\n-- pick_keyframes 的三种情况 --")
pick_keyframes = importlib.import_module("pixlion_medialoader.prompt_compile").pick_keyframes

f, l = pick_keyframes([])
assert (f, l) == (None, None)
f, l = pick_keyframes([{"id": "a", "kind": "image"}])
assert f["id"] == "a" and l is None, "单图应自动当首帧"
f, l = pick_keyframes([{"id": "a", "kind": "image"}, {"id": "b", "kind": "image"}])
assert (f["id"], l["id"]) == ("a", "b"), "没标角色应回落成前两张"
f, l = pick_keyframes([{"id": "a", "kind": "image", "role": "last"}, {"id": "b", "kind": "image"}])
assert (f, l["id"]) == (None, "a"), "标了尾帧就不该再自动补首帧"
print("  OK 四种情况都对（空 / 单图 / 未标回落 / 只标尾帧）")

# ------------------------------------------------ 外部文本节点
print("\n-- 接了外部文本节点：以外部文本为准 --")
box6 = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="框里写的应该被忽略",
    media_data=raw, mode="参考生视频", prompt_text="参考 @图1 的女孩",
)
compiled6, pack6 = box6.args
print("  compiled:", repr(compiled6))
print("  prompt_source:", pack6["prompt_source"], "| ui:", box6.ui["prompt_source"])
assert "框里写的应该被忽略" not in compiled6, "外部文本没盖住本地提示词"
assert pack6["prompt_source"] == "external"

print("\n-- 外部文本是空白：回退到框里的 --")
box7 = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="只认框里的",
    media_data=raw, mode="参考生视频", prompt_text="   ",
)
compiled7, pack7 = box7.args
print("  compiled:", repr(compiled7), "| prompt_source:", pack7["prompt_source"])
assert pack7["prompt_source"] == "local"

# ------------------------------------------------ 模式互斥拦截
print("\n-- 图生模式引用视频应报错 --")
try:
    nodes_mod.PixLionMediaBox.execute(
        video_max_edge=1280, append_legend=False, prompt="用 @视频1 的动作",
        media_data=raw2, mode="图生 / 首尾帧",
    )
except ValueError as exc:
    print("OK 拦截：", exc)

print("\n-- 图生模式缺 vae 应报错 --")
try:
    nodes_mod.PixLionMediaRefToVideo.execute(
        clip="C", width=1344, height=768, length=124, media=pack2
    )
except ValueError as exc:
    print("OK 拦截：", exc)

print("\n-- 旧素材包（无 mode）应默认走参考模式 --")
legacy = {
    "version": 1,
    "prompt": "x",
    "counters": {"image": 1, "video": 0, "audio": 0},
    "refs": {"ref_images": {}, "ref_videos": {}, "ref_video_audios": {}, "ref_audios": {}},
}
captured.clear()
out_legacy = nodes_mod.PixLionMediaRefToVideo.execute(
    clip="C", width=1344, height=768, length=124, media=legacy
)
print("  走参考分支:", "ref" in captured and "i2v" not in captured, "| ui:", out_legacy.ui["summary"])

print("\n== 未接素材库应报错 ==")
try:
    nodes_mod.PixLionMediaRefToVideo.execute(
        clip="C", width=1344, height=768, length=124, media=None
    )
except ValueError as exc:
    print("OK 拦截：", exc)

print("\n== 上限校验（参考模式） ==")
many = [{"id": f"i{i}", "kind": "image", "file": "pixlion_media/_selftest/test_img.png"} for i in range(10)]
try:
    nodes_mod.PixLionMediaBox.execute(
        video_max_edge=1280, append_legend=False, prompt="x",
        media_data=__import__("json").dumps(many), mode="参考生视频",
    )
except ValueError as exc:
    print("OK 拦截：", exc)

print("\n== 图生模式 10 张图不拦截，只取前 2 张 ==")
box5 = nodes_mod.PixLionMediaBox.execute(
    video_max_edge=1280, append_legend=False, prompt="x",
    media_data=__import__("json").dumps(many), mode="图生 / 首尾帧",
)
_, pack5 = box5.args
print("  counters:", pack5["counters"], "| summary:", box5.ui["summary"])

print("\n== 非法 @ ==")
try:
    nodes_mod.PixLionMediaBox.execute(
        video_max_edge=1280, append_legend=False, prompt="看 @图9", media_data=raw,
        mode="参考生视频",
    )
except ValueError as exc:
    print("OK 拦截：", exc)

print("\n== 模式工具函数 ==")
pc = __import__("pixlion_medialoader.prompt_compile", fromlist=["*"])
for value in ["参考生视频", "图生 / 首尾帧", "image", "reference", "", None, "乱写的"]:
    print(f"  normalize_mode({value!r}) -> {pc.normalize_mode(value)!r}")

import shutil
shutil.rmtree(work, ignore_errors=True)
print("\nALL DONE（已清理 _selftest 临时素材）")
