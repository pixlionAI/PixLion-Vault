"""把「@素材」编译成 MiniMax H3 认识的多模态标签。

MiniMax H3 的 tokenizer（comfy/text_encoders/minimax.py）按 **呈现顺序** 编号：
    先所有参考图 -> 再逐个参考视频（有原声时，原声的 <Audio j> 排在该 <Video k> 之前）
    -> 最后是独立参考音频
三类各自独立地从 1 开始计数，所以提示词里必须写 <Picture i> / <Video k> / <Audio j>。

本模块提供与之一致的编号表，并把用户输入的 @图1 / @视频1 / @视频1原声 / @音频1
替换成对应标签，这样提示词写法对人友好、对模型正确。

三种模式（前两种对应内置的 MiniMaxH3ImageToVideo，第三种对应 MiniMaxH3ReferenceToVideo）：

  i2v        图生视频（0 图 = 文生视频，1 图 = 首帧，多图只认首帧）
             图片通过 first_frame 传进模型，**不产生 <Picture> 标签**；
             @图1 仍然认，编译时换成「首帧」这个词。

  keyframes  首尾帧（固定两个槽位：首帧 + 尾帧，各一张）
             首帧 → first_frame，尾帧 → last_frame，同样不产生 <Picture> 标签；
             @图1 / @图2 编译成「首帧 / 尾帧」，只给尾帧也合法。

  reference  参考生视频（数字人 = 本模式 + 1 图 + 1 音频）
             图 ≤9 / 视频 ≤3 / 音频 ≤3，全部按上述规则编号并替换成标签。

图生视频 / 首尾帧下，视频和音频不参与，出现 @视频 / @音频 会直接报错。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------- 模式

#: 三个模式，和后端两个内置节点一一对应：
#:   i2v       图生视频 —— 只认 1 张图，当首帧
#:   keyframes 首尾帧   —— 固定两个槽位（首帧 / 尾帧），各一张
#:   reference 参考生视频 —— 图 ≤9 / 视频 ≤3 / 音频 ≤3，全部按编号参与
MODE_I2V = "i2v"
MODE_KEYFRAMES = "keyframes"
MODE_REFERENCE = "reference"

#: 旧版本只有「图生 / 首尾帧」一个模式（1 图当首帧、2 图当首尾帧）。
#: 拆成两个模式后，旧值统一落到「首尾帧」：只有 1 张图时行为与旧版完全一致。
LEGACY_MODE_IMAGE = "image"
LEGACY_LABELS = {"图生 / 首尾帧": MODE_KEYFRAMES}

MODE_LABELS = {
    MODE_I2V: "图生视频",
    MODE_KEYFRAMES: "首尾帧",
    MODE_REFERENCE: "参考生视频",
}
MODE_BY_LABEL = {label: key for key, label in MODE_LABELS.items()}

#: 下拉框的选项顺序与文案（前端顺序与这里保持一致）
MODE_OPTIONS = [MODE_LABELS[MODE_I2V], MODE_LABELS[MODE_KEYFRAMES], MODE_LABELS[MODE_REFERENCE]]

#: 首尾帧模式下最多认两张图：首帧、尾帧各一张（具体是哪两张看 item["role"]）
MAX_KEYFRAMES = 2

#: 参考生视频最多 9 张参考图（与 MiniMax H3 的上限一致）
MAX_REFERENCE_IMAGES = 9

ROLE_FIRST = "首帧"
ROLE_LAST = "尾帧"

#: items[i]["role"] 里存的值（前端口径，和上面的中文展示名分开：存英文 key，显示中文）
KEY_FIRST = "first"
KEY_LAST = "last"


def pick_keyframes(items: list[dict], mode: str = MODE_KEYFRAMES) -> tuple[dict | None, dict | None]:
    """挑出首帧 / 尾帧这两张图，返回 (first_item, last_item)。

    规则（前端 `MediaLoaderUI.pickKeyframes()` 必须一模一样）：

    1. 先看手工指定的 `item["role"]`（`"first"` / `"last"`），各取第一张；
    2. 一张都没手工标过，才回落到老行为：第 1 张图首帧、第 2 张图尾帧。

    只标尾帧是合法用法（只要结尾收束到某张图、开头不指定），这时 first 返回 None。

    `图生视频` 只认一张图（首帧），尾帧恒为 None —— 槽位只有一个，多出来的图不参与。
    """
    images = [it for it in items if it.get("kind") == "image"]
    first = next((it for it in images if it.get("role") == KEY_FIRST), None)
    last = next((it for it in images if it.get("role") == KEY_LAST), None)

    if normalize_mode(mode) == MODE_I2V:
        return (first or (images[0] if images else None)), None

    if first is not None or last is not None:
        return first, last
    return (images[0] if images else None), (images[1] if len(images) > 1 else None)

# @图1 / @图片1 / @图一（不支持） / @视频1 / @视频1原声 / @原声1 / @独立音频1 / @音频1
MENTION_RE = re.compile(
    r"@(?:"
    r"(?P<video_sound>(?:视频|video)\s*(?P<vs_idx>\d+)\s*原声)"
    r"|(?P<sound_only>原声\s*(?P<so_idx>\d+))"
    r"|(?P<standalone>独立音频\s*(?P<sa_idx>\d+))"
    r"|(?P<kind>图片|图|pic|image|视频|video|音频|audio)\s*(?P<idx>\d+)"
    r")",
    re.IGNORECASE,
)

KIND_ALIASES = {
    "图片": "image",
    "图": "image",
    "pic": "image",
    "image": "image",
    "视频": "video",
    "video": "video",
    "音频": "audio",
    "audio": "audio",
}

TAG_TEXT = {"image": "Picture", "video": "Video", "audio": "Audio"}


def normalize_mode(value) -> str:
    """把中文标签 / 内部 key / 旧值 / 空值统一成内部 key，未知值一律按参考生视频处理。"""
    text = str(value or "").strip()
    if text in MODE_LABELS:
        return text
    if text in MODE_BY_LABEL:
        return MODE_BY_LABEL[text]
    if text == LEGACY_MODE_IMAGE or text in LEGACY_LABELS:
        return LEGACY_LABELS.get(text, MODE_KEYFRAMES)
    return MODE_REFERENCE


def is_keyframe_mode(value) -> bool:
    """图生视频 / 首尾帧：走 MiniMaxH3ImageToVideo，只吃图片，不产生 <Picture> 标签。"""
    return normalize_mode(value) in (MODE_I2V, MODE_KEYFRAMES)


def mode_label(value) -> str:
    return MODE_LABELS[normalize_mode(value)]


def _tidy(text: str) -> str:
    """移除 @ 引用后常留下连续空格，压成一个并去掉首尾空白。"""
    return re.sub(r"[ \t]{2,}", " ", text).strip()


# ---------------------------------------------------------------- 编号表

def tag_map(items: list[dict], mode: str = MODE_REFERENCE) -> dict:
    """返回 {item_id: tag} 以及 {item_id:audio 的 tag}，与 tokenizer 的编号完全一致。

    返回结构：
        {
          "mode":      "reference",
          "tags":      {item_id: "<Picture 1>"},
          "audio_tags": {item_id: "<Audio 1>"},   # 视频自带原声 / 独立音频
          "folders":   {item_id: 展示用短标签 "@图1"},
          "roles":     {item_id: "首帧"},          # 仅图生模式有值
          "counters":  {"image": n, "video": n, "audio": n},
          "order":     [item_id, ...],            # 呈现顺序
        }
    """
    mode = normalize_mode(mode)
    tags: dict[str, str] = {}
    audio_tags: dict[str, str] = {}
    folders: dict[str, str] = {}
    roles: dict[str, str] = {}
    order: list[str] = []
    counter = {"image": 0, "video": 0, "audio": 0}

    images = [it for it in items if it.get("kind") == "image"]
    videos = [it for it in items if it.get("kind") == "video"]
    audios = [it for it in items if it.get("kind") == "audio"]

    # ---- 图生视频 / 首尾帧：只认首帧（和尾帧）一两张，不给 H3 标签
    if is_keyframe_mode(mode):
        first, last = pick_keyframes(items, mode)
        picked = [it for it in (first, last) if it is not None]
        for item in picked:
            counter["image"] += 1
            folders[item["id"]] = f"@图{counter['image']}"
            roles[item["id"]] = ROLE_FIRST if item is first else ROLE_LAST
            order.append(item["id"])
        return {
            "mode": mode,
            "tags": tags,
            "audio_tags": audio_tags,
            "folders": folders,
            "roles": roles,
            "counters": counter,
            "order": order,
        }

    # ---- 参考生视频：三类各自从 1 编号
    for item in images:
        counter["image"] += 1
        index = counter["image"]
        tags[item["id"]] = f"<Picture {index}>"
        folders[item["id"]] = f"@图{index}"
        order.append(item["id"])

    for item in videos:
        counter["video"] += 1
        index = counter["video"]
        # 有原声时，原声的 Audio 序号先占位（与内置节点 append 顺序一致）
        if item.get("keepAudio") and item.get("hasAudio"):
            counter["audio"] += 1
            audio_tags[item["id"]] = f"<Audio {counter['audio']}>"
        tags[item["id"]] = f"<Video {index}>"
        folders[item["id"]] = f"@视频{index}"
        order.append(item["id"])

    for item in audios:
        counter["audio"] += 1
        index = counter["audio"]
        audio_tags[item["id"]] = f"<Audio {index}>"
        folders[item["id"]] = f"@音频{index}"
        order.append(item["id"])

    return {
        "mode": mode,
        "tags": tags,
        "audio_tags": audio_tags,
        "folders": folders,
        "roles": roles,
        "counters": counter,
        "order": order,
    }


# ---------------------------------------------------------------- 参考生视频

def _resolve(match: re.Match, table: dict) -> tuple[str, str] | None:
    """把一次 @ 命中解析成 (标签, 展示短标签)。"""
    tags = table["tags"]
    audio_tags = table["audio_tags"]
    folders = table["folders"]
    counters = table["counters"]

    def by_kind(kind: str, index: int) -> tuple[str, str] | None:
        wanted = f"@图{index}" if kind == "image" else (
            f"@视频{index}" if kind == "video" else f"@音频{index}"
        )
        for item_id, short in folders.items():
            if short == wanted:
                tag = tags.get(item_id) or audio_tags.get(item_id)
                if tag:
                    return tag, short
        return None

    if match.group("video_sound"):
        index = int(match.group("vs_idx"))
        video_items = [i for i, s in folders.items() if s == f"@视频{index}"]
        if not video_items:
            return None
        tag = audio_tags.get(video_items[0])
        if not tag:
            return None
        return tag, f"@视频{index}原声"

    if match.group("sound_only"):
        index = int(match.group("so_idx"))
        video_items = [i for i, s in folders.items() if s == f"@视频{index}"]
        if not video_items:
            return None
        tag = audio_tags.get(video_items[0])
        if not tag:
            return None
        return tag, f"@视频{index}原声"

    if match.group("standalone"):
        index = int(match.group("sa_idx"))
        audio_items = [i for i, s in folders.items() if s.startswith("@音频")]
        if index < 1 or index > len(audio_items):
            return None
        item_id = audio_items[index - 1]
        return audio_tags[item_id], folders[item_id]

    kind = KIND_ALIASES.get((match.group("kind") or "").lower())
    if kind is None:
        return None
    index = int(match.group("idx"))
    if index < 1 or index > counters[kind]:
        return None
    return by_kind(kind, index)


# ---------------------------------------------------------------- 图生 / 首尾帧

def _keyframe_reference(match: re.Match, table: dict) -> bool:
    """图生模式下这次 @ 命中是否是「存在的图片引用」。"""
    if match.group("video_sound") or match.group("sound_only") or match.group("standalone"):
        return False
    kind = KIND_ALIASES.get((match.group("kind") or "").lower())
    if kind != "image":
        return False
    index = int(match.group("idx"))
    return f"@图{index}" in table["folders"].values()


# ---------------------------------------------------------------- 编译入口

def compile_prompt(
    prompt: str,
    items: list[dict],
    append_legend: bool = False,
    mode: str = MODE_REFERENCE,
) -> tuple[str, str]:
    """返回 (给模型看的提示词, 给人看的素材对照表)。"""
    mode = normalize_mode(mode)
    table = tag_map(items, mode)
    text = str(prompt or "")

    if is_keyframe_mode(mode):
        return _compile_keyframes(text, table)

    unresolved: list[str] = []
    used: list[tuple[str, str]] = []  # (短标签, 标签)

    def replace(match: re.Match) -> str:
        resolved = _resolve(match, table)
        if resolved is None:
            unresolved.append(match.group(0))
            return match.group(0)
        tag, short = resolved
        if (short, tag) not in used:
            used.append((short, tag))
        return tag

    compiled = _tidy(MENTION_RE.sub(replace, text))

    if unresolved:
        tokens = "、".join(dict.fromkeys(unresolved))
        raise ValueError(
            f"提示词引用了不存在的素材：{tokens}。请在节点里上传对应素材，或点素材卡片重新插入引用。"
        )

    legend_lines = []
    for item in items:
        short = table["folders"].get(item["id"])
        if not short:
            continue
        name = item.get("name") or item["id"]
        tag = table["tags"].get(item["id"])
        audio_tag = table["audio_tags"].get(item["id"])
        if tag:
            legend_lines.append(f"{tag} = {name}")
        if audio_tag:
            suffix = " 的原声" if item.get("kind") == "video" else ""
            legend_lines.append(f"{audio_tag} = {name}{suffix}")

    if not compiled:
        tags = [t for t in table["tags"].values()]
        compiled = (
            " ".join(tags) + " 依据以上参考素材生成自然连贯的视频，保持主体、场景、动作与音色一致。"
            if tags
            else "生成一段自然连贯的视频。"
        )

    if append_legend and legend_lines:
        compiled += "\n\n参考素材对照：\n" + "\n".join(legend_lines)

    return compiled, "\n".join(legend_lines)


def _compile_keyframes(text: str, table: dict) -> tuple[str, str]:
    """图生视频 / 首尾帧：@图N 换成「首帧 / 尾帧」两个词，不产生 <Picture> 标签。

    不直接把 @图1 删掉，是因为「@图1 的女孩」删掉后就断成「 的女孩」；
    换成「首帧 / 尾帧」既保持句子通顺，也和缩略图角标用词一致。
    """
    roles = table["roles"]
    unresolved: list[str] = []

    def replace(match: re.Match) -> str:
        if not _keyframe_reference(match, table):
            unresolved.append(match.group(0))
            return match.group(0)
        index = int(match.group("idx"))
        short = f"@图{index}"
        for item_id, folder in table["folders"].items():
            if folder == short:
                return roles.get(item_id) or ""
        return ""

    compiled = _tidy(MENTION_RE.sub(replace, text))
    # 「首帧 的女孩」里那个空格是插入引用时自动补的，中文之间留着反而别扭
    compiled = re.sub(r"(首帧|尾帧)[ \t]+(?=[\u4e00-\u9fff])", r"\1", compiled)

    if unresolved:
        tokens = "、".join(dict.fromkeys(unresolved))
        if table.get("mode") == MODE_I2V:
            raise ValueError(
                f"图生视频模式只认 1 张图（就是首帧），用不了 {tokens}。"
                "需要两张图做首尾帧就切「首尾帧」，要参考视频或音频就切「参考生视频」。"
            )
        raise ValueError(
            "首尾帧模式只在图片之间做首尾帧，用不了 "
            f"{tokens}。该模式最多认 {MAX_KEYFRAMES} 张图（首帧 + 尾帧各一张，"
            "在图片库顶部的两个槽位里指定）；要参考视频或音频，请把节点模式切成「参考生视频」。"
        )

    if not compiled:
        compiled = "生成一段自然连贯的视频，保持主体与场景连续。"

    return compiled, ""


def describe(items: list[dict], mode: str = MODE_REFERENCE) -> str:
    """节点上显示的简短摘要。"""
    mode = normalize_mode(mode)

    if is_keyframe_mode(mode):
        first, last = pick_keyframes(items, mode)
        if mode == MODE_I2V:
            return "图生视频 · 1 图" if first is not None else "文生视频 · 0 图"
        if first is not None and last is not None:
            return "首尾帧 · 2 图"
        if first is not None:
            return "仅首帧 · 结尾自由"
        if last is not None:
            return "仅尾帧 · 结尾收束到这张"
        return "文生视频 · 0 图"
    table = tag_map(items, mode)
    counters = table["counters"]
    parts = []
    for kind, label in (("image", "图"), ("video", "视频"), ("audio", "音频")):
        if counters[kind]:
            parts.append(f"{counters[kind]}{label}")
    return "参考生视频 · " + ("·".join(parts) if parts else "无素材")
