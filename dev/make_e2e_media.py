"""生成 E2E 用的三件测试素材：图 / 带原声的视频 / 音频。

只写到 ComfyUI 的 input/pixlion_media/_e2e/ 下，不碰模型目录。

    python make_e2e_media.py D:/AI/ComfyUI-Pro2.3/ComfyUI
"""
import math
import os
import struct
import sys
import wave

import av
import numpy as np
from PIL import Image, ImageDraw

OUT_SUB = os.path.join("input", "pixlion_media", "_e2e")


def make_image(path, w=512, h=512):
    img = Image.new("RGB", (w, h), (34, 40, 52))
    d = ImageDraw.Draw(img)
    # 简单几何图形，方便一眼认出是测试图
    d.ellipse([w * 0.28, h * 0.18, w * 0.72, h * 0.62], fill=(232, 168, 124))
    d.ellipse([w * 0.38, h * 0.34, w * 0.44, h * 0.40], fill=(20, 20, 24))
    d.ellipse([w * 0.56, h * 0.34, w * 0.62, h * 0.40], fill=(20, 20, 24))
    d.arc([w * 0.42, h * 0.40, w * 0.58, h * 0.54], 20, 160, fill=(80, 40, 30), width=4)
    d.polygon([(w * 0.12, h), (w * 0.5, h * 0.6), (w * 0.88, h)], fill=(64, 88, 140))
    d.text((14, 14), "PIXLION E2E GIRL", fill=(200, 210, 230))
    img.save(path, quality=92)


def make_video(path, seconds=4.0, fps=24, w=640, h=360, with_audio=True):
    container = av.open(path, mode="w")
    vs = container.add_stream("libx264", rate=fps)
    vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
    asr = 44100
    if with_audio:
        ast = container.add_stream("aac", rate=asr)
        ast.layout = "mono"

    total = int(seconds * fps)
    for i in range(total):
        t = i / fps
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        # 背景
        arr[:, :] = (28, 34, 46)
        # 移动的方块
        cx = int(w * (0.15 + 0.7 * (t / seconds)))
        cy = int(h * 0.5 + math.sin(t * 3) * 40)
        x0, x1 = max(0, cx - 60), min(w, cx + 60)
        y0, y1 = max(0, cy - 60), min(h, cy + 60)
        arr[y0:y1, x0:x1] = (240, 176, 90)
        # 时间码（白条长度表示进度）
        arr[8:18, 8:8 + int((w - 16) * (t / seconds))] = (120, 220, 160)
        frame = av.VideoFrame.from_ndarray(arr, format="rgb24")
        for pkt in vs.encode(frame):
            container.mux(pkt)
    for pkt in vs.encode():
        container.mux(pkt)

    if with_audio:
        step = 1024
        n = int(seconds * asr)
        for start in range(0, n, step):
            idx = np.arange(start, min(start + step, n))
            tt = idx / asr
            sig = 0.25 * np.sin(2 * math.pi * 220 * tt) + 0.12 * np.sin(2 * math.pi * 440 * tt)
            pcm = (sig * 32767).astype(np.int16)
            af = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format="s16", layout="mono")
            af.sample_rate = asr
            af.pts = start
            for pkt in ast.encode(af):
                container.mux(pkt)
        for pkt in ast.encode():
            container.mux(pkt)

    container.close()


def make_wav(path, seconds=3.0, sr=44100):
    n = int(seconds * sr)
    t = np.arange(n) / sr
    # 两段音，方便听出不同
    sig = 0.3 * np.sin(2 * math.pi * 330 * t) * (np.sin(2 * math.pi * 2.0 * t) > -0.2)
    pcm = (np.clip(sig, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(pcm.tobytes())


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else r"D:/AI/ComfyUI-Pro2.3/ComfyUI"
    out = os.path.join(root, OUT_SUB)
    os.makedirs(out, exist_ok=True)
    make_image(os.path.join(out, "girl.png"))
    make_video(os.path.join(out, "walk.mp4"))
    make_wav(os.path.join(out, "voice.wav"))
    for f in sorted(os.listdir(out)):
        p = os.path.join(out, f)
        print(f"{f:14s} {os.path.getsize(p):>9,d} bytes")


if __name__ == "__main__":
    main()
