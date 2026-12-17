"""把「高质量minimaxH3官流单采+4k高清直出.json」改造成「媒体框版」副本。

结构（拆成两个节点）：
    🦁 媒体框（上传/裁剪/@素材） --素材包(PIXLION_MEDIA)--> 🦁 H3 参考条件 --> 采样器

做的事：
  1. 删除 136(MiniMaxH3ReferenceToVideo) / 138(提示词) / 6×LoadImage / 3×LoadAudio
  2. 插入 900 PixLionMediaRefToVideo（参考条件）与 902 PixLionMediaBox（媒体框）
  3. 素材来源与输出接线全部照旧，媒体框的「素材包」接到参考条件的 media 输入
  4. 清掉因此变空的「参考图1-6」「参考音频」分组，加一张用法说明 Note
  5. 图结构一致性校验 + 新节点自动避开已有节点

用法：
    python dev/make_workflow_variant.py
"""

from __future__ import annotations

import json
from pathlib import Path

# 整合包目录换过好几次，按顺序探测第一个存在的 workflows 目录
_WF_CANDIDATES = [
    r"D:\AI\ComfyUI-Pro2026\ComfyUI\user\default\workflows",
    r"D:\AI\ComfyUI-Pro2.3\ComfyUI\user\default\workflows",
    r"D:\AI\ComfyUI-Pro\ComfyUI\user\default\workflows",
]
WORKFLOW_DIR = next((Path(p) for p in _WF_CANDIDATES if Path(p).is_dir()), Path(_WF_CANDIDATES[0]))
SRC = WORKFLOW_DIR / "高质量minimaxH3官流单采+4k高清直出.json"
DST = WORKFLOW_DIR / "高质量minimaxH3官流单采+4k高清直出【媒体加载器版】.json"

DROP_NODES = {136, 137, 138, 139, 167, 171, 172, 173, 174, 193, 194}
DROP_GROUPS = {"参考图1-6", "参考音频"}

COND_ID = 900          # 🦁 H3 参考条件
NOTE_ID = 901          # 用法说明
BOX_ID = 902           # 🦁 媒体框

COND_TYPE = "PixLionMediaRefToVideo"
BOX_TYPE = "PixLionMediaBox"
PACK_TYPE = "PIXLION_MEDIA"

# (源节点, 输出槽位, 目标输入名, 类型)
WIRES = [
    (128, 0, "clip", "CLIP"),
    (119, 0, "vae", "VAE"),
    (120, 0, "audio_vae", "VAE"),
    (115, 0, "width", "INT"),
    (115, 1, "height", "INT"),
    (131, 1, "length", "INT"),
]

HELP_TEXT = """🦁 媒体框 + H3 参考条件（两步走）

【媒体框】
1. 面板右上角 ＋图片 / ＋视频 / ＋音频，或直接把文件拖进列表面板。
2. 视频、音频点「✂ 裁剪」拖两个滑块定区间（0.05s 精度）。
   视频勾「保留原声」会把音轨作为独立的 <Audio> 参考一起送进去。
3. 提示词里敲 @ 选素材：
   参考 @图1 的女孩，动作参考 @视频1，环境声用 @视频1原声，音色用 @音频1
   会自动编译成 <Picture 1> / <Video 1> / <Audio 1>。
4. 「素材包」输出 → 接到「H3 参考条件」的 media 输入。

【H3 参考条件】
接 clip / vae / audio_vae / 宽 高 帧数，输出 正向条件 + 音视频潜空间。
正向条件 → BasicGuider.conditioning
音视频潜空间 → SamplerCustomAdvanced.latent_image

限制：参考图 ≤9、参考视频 ≤3（每段 2–15s）、参考音频 ≤3。"""


def node_box(node: dict) -> tuple[float, float, float, float]:
    x, y = node["pos"][:2]
    w, h = (node.get("size") or [300, 100])[:2]
    return x, y, x + w, y + h


def overlaps(box, others) -> bool:
    x1, y1, x2, y2 = box
    for ox1, oy1, ox2, oy2 in others:
        if ox1 < x2 and ox2 > x1 and oy1 < y2 and oy2 > y1:
            return True
    return False


def find_slot(size, anchor, others, tries=40):
    """以 anchor 为起点，向下/向右扫一个不压到别人节点的位置。"""
    ax, ay = anchor
    w, h = size
    for dy in range(tries):
        for dx in (0, 480, 960, -480, 1440):
            cand = (ax + dx, ay + dy * 60)
            if not overlaps((cand[0], cand[1], cand[0] + w, cand[1] + h), others):
                return [cand[0], cand[1]]
    raise SystemExit(f"找不到不重叠的位置（尺寸 {size}）")


def place_free(size, candidates, others):
    for cx, cy in candidates:
        box = (cx, cy, cx + size[0], cy + size[1])
        if not overlaps(box, others):
            return [cx, cy]
    raise SystemExit(f"找不到不重叠的位置（尺寸 {size}），请手动调整候选坐标")


def cond_node(pos) -> dict:
    inputs = [
        {"label": "clip", "name": "clip", "type": "CLIP", "link": None},
        {"label": "vae", "name": "vae", "shape": 7, "type": "VAE", "link": None},
        {"label": "audio_vae", "name": "audio_vae", "shape": 7, "type": "VAE", "link": None},
        {"label": "width", "name": "width", "type": "INT", "widget": {"name": "width"}, "link": None},
        {"label": "height", "name": "height", "type": "INT", "widget": {"name": "height"}, "link": None},
        {"label": "length", "name": "length", "type": "INT", "widget": {"name": "length"}, "link": None},
        {"label": "ref_image_size", "name": "ref_image_size", "type": "COMBO",
         "widget": {"name": "ref_image_size"}, "link": None},
        {"label": "media", "name": "media", "shape": 7, "type": PACK_TYPE, "link": None},
    ]
    outputs = [
        {"label": "正向条件", "name": "positive", "type": "CONDITIONING", "links": [], "slot_index": 0},
        {"label": "音视频潜空间", "name": "LATENT", "type": "LATENT", "links": [], "slot_index": 1},
        {"label": "编译提示词", "name": "prompt_text", "type": "STRING", "links": [], "slot_index": 2},
    ]
    return {
        "id": COND_ID,
        "type": COND_TYPE,
        "title": "🦁 H3 参考条件（原 136 的活）",
        "pos": list(pos),
        "size": [400, 400],
        "flags": {},
        "order": 31,
        "mode": 0,
        "inputs": inputs,
        "outputs": outputs,
        "properties": {"Node name for S&R": COND_TYPE},
        "widgets_values": [1344, 768, 124, "match"],
        "widgets_values_named": {
            "width": 1344, "height": 768, "length": 124, "ref_image_size": "match",
        },
    }


def box_node(pos) -> dict:
    inputs = [
        {"label": "video_max_edge", "name": "video_max_edge", "type": "INT",
         "widget": {"name": "video_max_edge"}, "link": None},
        {"label": "append_legend", "name": "append_legend", "type": "BOOLEAN",
         "widget": {"name": "append_legend"}, "link": None},
        {"label": "prompt", "name": "prompt", "type": "STRING",
         "widget": {"name": "prompt"}, "link": None},
        {"label": "media_data", "name": "media_data", "type": "STRING",
         "widget": {"name": "media_data"}, "link": None},
    ]
    outputs = [
        {"label": "提示词", "name": "prompt", "type": "STRING", "links": [], "slot_index": 0},
        {"label": "素材包", "name": "pack", "type": PACK_TYPE, "links": [], "slot_index": 1},
    ]
    return {
        "id": BOX_ID,
        "type": BOX_TYPE,
        "title": "🦁 媒体框（上传 / 裁剪 / @素材）",
        "pos": list(pos),
        "size": [470, 780],
        "flags": {},
        "order": 0,
        "mode": 0,
        "inputs": inputs,
        "outputs": outputs,
        "properties": {"Node name for S&R": BOX_TYPE},
        "widgets_values": [1280, False, "", "[]"],
        "widgets_values_named": {
            "video_max_edge": 1280, "append_legend": False, "prompt": "", "media_data": "[]",
        },
    }


def note_node(pos) -> dict:
    return {
        "id": NOTE_ID,
        "type": "Note",
        "pos": list(pos),
        "size": [430, 360],
        "flags": {},
        "order": 0,
        "mode": 0,
        "inputs": [],
        "outputs": [],
        "title": "怎么用",
        "properties": {"text": ""},
        "widgets_values": [HELP_TEXT],
    }


def slot_of(node: dict, name: str) -> int:
    for index, item in enumerate(node.get("inputs", [])):
        if item.get("name") == name:
            return index
    raise KeyError(f"{node['type']} 没有输入 {name}")


def main() -> None:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in data["nodes"]}
    for nid in DROP_NODES:
        if nid not in nodes:
            raise SystemExit(f"原工作流里没有节点 {nid}，脚本和文件不匹配")

    old_pos = nodes[136]["pos"]
    state = {"last_link_id": max([l[0] for l in data["links"]] + [data.get("last_link_id", 0)])}

    # 1. 删节点 / 删连线
    data["nodes"] = [n for n in data["nodes"] if n["id"] not in DROP_NODES]
    data["links"] = [l for l in data["links"] if l[1] not in DROP_NODES and l[3] not in DROP_NODES]

    alive = {l[0] for l in data["links"]}
    for node in data["nodes"]:
        for socket in node.get("inputs", []) + node.get("outputs", []):
            if socket.get("link") is not None and socket["link"] not in alive:
                socket["link"] = None
            if isinstance(socket.get("links"), list):
                socket["links"] = [l for l in socket["links"] if l in alive]

    # 2. 找空位放两个新节点 + Note
    occupied = [node_box(n) for n in data["nodes"]]
    cond_pos = find_slot([400, 400], (old_pos[0], old_pos[1]), occupied)
    occupied.append((cond_pos[0], cond_pos[1], cond_pos[0] + 400, cond_pos[1] + 400))
    box_pos = find_slot([470, 780], (cond_pos[0], cond_pos[1] + 460), occupied)
    occupied.append((box_pos[0], box_pos[1], box_pos[0] + 470, box_pos[1] + 780))
    note_pos = find_slot([430, 360], (box_pos[0], box_pos[1] + 820), occupied)

    # 3. 建节点
    cond = cond_node(cond_pos)
    box = box_node(box_pos)
    note = note_node(note_pos)
    data["nodes"].extend([cond, box, note])
    nodes[cond["id"]] = cond
    nodes[box["id"]] = box

    # 4. 接线：素材来源 → 参考条件
    for src_id, src_slot, input_name, type_name in WIRES:
        source = nodes[src_id]
        target_slot = slot_of(cond, input_name)
        lid = state["last_link_id"] = state["last_link_id"] + 1
        data["links"].append([lid, src_id, src_slot, cond["id"], target_slot, type_name])
        cond["inputs"][target_slot]["link"] = lid
        bucket = source["outputs"][src_slot].get("links")
        if not isinstance(bucket, list):
            bucket = source["outputs"][src_slot]["links"] = []
        bucket.append(lid)

    # 5. 媒体框 --素材包(slot 1)--> 参考条件
    lid = state["last_link_id"] = state["last_link_id"] + 1
    target_slot = slot_of(cond, "media")
    data["links"].append([lid, box["id"], 1, cond["id"], target_slot, PACK_TYPE])
    cond["inputs"][target_slot]["link"] = lid
    box["outputs"][1]["links"] = [lid]

    # 6. 参考条件 → BasicGuider / SamplerCustomAdvanced
    guider, sampler = nodes[126], nodes[125]
    for src_slot, target, in_name, type_name in (
        (0, guider, "conditioning", "CONDITIONING"),
        (1, sampler, "latent_image", "LATENT"),
    ):
        target_slot = slot_of(target, in_name)
        lid = state["last_link_id"] = state["last_link_id"] + 1
        data["links"].append([lid, cond["id"], src_slot, target["id"], target_slot, type_name])
        cond["outputs"][src_slot]["links"] = [lid]
        target["inputs"][target_slot]["link"] = lid

    # 7. 分组与收尾
    data["groups"] = [g for g in data.get("groups", []) if g.get("title") not in DROP_GROUPS]
    data["last_node_id"] = max(n["id"] for n in data["nodes"]) + 1
    data["last_link_id"] = state["last_link_id"]

    validate(data)

    DST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写出：{DST}")
    print(f"节点 {len(data['nodes'])} 个，连线 {len(data['links'])} 条")
    print("位置：参考条件", [round(v) for v in cond_pos],
          "| 媒体框", [round(v) for v in box_pos],
          "| Note", [round(v) for v in note_pos])


def validate(data: dict) -> None:
    nodes = {n["id"]: n for n in data["nodes"]}
    links = {l[0]: l for l in data["links"]}
    problems: list[str] = []

    for lid, src, sslot, dst, dslot, typ in data["links"]:
        if src not in nodes:
            problems.append(f"link{lid} 源节点 {src} 不存在")
            continue
        if dst not in nodes:
            problems.append(f"link{lid} 目标节点 {dst} 不存在")
            continue
        out_links = nodes[src]["outputs"][sslot].get("links") or []
        if lid not in out_links:
            problems.append(f"link{lid} 未登记在 {src}.outputs[{sslot}].links")
        if dslot >= len(nodes[dst].get("inputs", [])):
            problems.append(f"link{lid} 目标槽位 {dslot} 越界")
        elif nodes[dst]["inputs"][dslot].get("link") != lid:
            problems.append(f"link{lid} 目标槽位 {dst}.inputs[{dslot}].link 未指回")

    for nid, node in nodes.items():
        for index, socket in enumerate(node.get("inputs", [])):
            link = socket.get("link")
            if link is not None and link not in links:
                problems.append(f"{nid}.inputs[{index}] 引用了不存在的 link{link}")
            elif link is not None and links[link][3] != nid:
                problems.append(f"{nid}.inputs[{index}] 的 link{link} 目标不是本节点")
        for index, socket in enumerate(node.get("outputs", [])):
            for link in socket.get("links") or []:
                if link not in links:
                    problems.append(f"{nid}.outputs[{index}] 引用了不存在的 link{link}")
                elif links[link][1] != nid:
                    problems.append(f"{nid}.outputs[{index}] 的 link{link} 源不是本节点")

    if problems:
        raise SystemExit("图结构校验失败：\n" + "\n".join(problems[:20]))
    print("图结构校验通过")


if __name__ == "__main__":
    main()
