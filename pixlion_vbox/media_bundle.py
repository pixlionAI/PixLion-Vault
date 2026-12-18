"""素材库输出归一化：同时兼容 Vault 素材库包和旧 H3 三库 bundle。

Vault 的 🦁 图片库 / 音频库 / 视频库 / 素材库（``nodes.py``）输出的是「包」：
    {"version": 3, "mode": "reference", "items": [...], "refs": {...}, "keyframes": {...}}
已移除的 H3 三库输出的是「bundle」：
    {"images": [...], "videos": [...], "audios": [...]}

两者都声明为 ``PIXLION_MEDIA``，下游（PixLion Vbox Setup / llama 对话）统一用
``coerce_media_bundle`` 归一成 bundle 再消费，避免一种格式被静默忽略。
"""

from __future__ import annotations

from collections.abc import Mapping

MEDIA_LIMITS = {"images": 9, "videos": 3, "audios": 3}

# Vault 的图生视频 / 首尾帧模式：图片在 keyframes 里，不走 refs
_KEYFRAME_MODES = {"i2v", "keyframes", "image", "图生视频", "首尾帧", "图生 / 首尾帧"}


def _ref_index(name: str) -> int:
    """`ref_image_3` → 3；键名不合规就排到最后，避免排序时炸掉。"""
    try:
        return int(str(name).rsplit("_", 1)[1])
    except (IndexError, ValueError, TypeError):
        return 1 << 30


def _sorted_refs(mapping) -> list:
    if not isinstance(mapping, Mapping):
        return []
    ordered = sorted(mapping.items(), key=lambda kv: _ref_index(kv[0]))
    return [value for _, value in ordered if value is not None]


def _vault_pack_to_bundle(pack: Mapping) -> dict[str, list]:
    refs = pack.get("refs") if isinstance(pack.get("refs"), Mapping) else {}
    keyframes = pack.get("keyframes") if isinstance(pack.get("keyframes"), Mapping) else {}
    mode = str(pack.get("mode") or "").strip()
    has_refs = any(refs.get(key) for key in ("ref_images", "ref_videos", "ref_audios"))
    if mode in _KEYFRAME_MODES or (not has_refs and keyframes):
        images = [
            frame for frame in (keyframes.get("first_frame"), keyframes.get("last_frame"))
            if frame is not None
        ]
        return {"images": images, "videos": [], "audios": []}
    return {
        "images": _sorted_refs(refs.get("ref_images")),
        "videos": _sorted_refs(refs.get("ref_videos")),
        "audios": _sorted_refs(refs.get("ref_audios")),
    }


def coerce_media_bundle(source) -> dict[str, list] | None:
    """把任意一种 PIXLION_MEDIA 载体归一成 {images, videos, audios}；不是素材包返回 None。"""
    if not isinstance(source, Mapping):
        return None
    if all(key in source for key in ("images", "videos", "audios")):
        bundle: dict[str, list] = {}
        for key in ("images", "videos", "audios"):
            values = source.get(key)
            bundle[key] = [value for value in values if value is not None] if isinstance(values, (list, tuple)) else []
        return bundle
    # Vault 包的标志是 refs / keyframes；Media / Media Bridge 的 {"source", "items"} 不算
    if "refs" in source or "keyframes" in source:
        return _vault_pack_to_bundle(source)
    return None


def merge_media_bundles(*sources) -> dict[str, list]:
    """合并多个 PIXLION_MEDIA（兼容两种格式），按图片/视频/音频分组保序，并遵守槽位上限。"""
    merged: dict[str, list] = {"images": [], "videos": [], "audios": []}
    for source in sources:
        bundle = coerce_media_bundle(source)
        if bundle is None:
            continue
        for key in ("images", "videos", "audios"):
            room = MEDIA_LIMITS[key] - len(merged[key])
            if room <= 0:
                continue
            merged[key].extend(bundle[key][:room])
    return merged
