# PixLion-Pro-H3
# H3 工作流专用节点包：llama 智能对话 + H3 主链节点
# 从 PixLion-Toolbox / 独立 llama 本地对话插件 / PixLion H3 合并而来，
# 所有节点 ID 保持原样，工作流无需改动。
# 素材统一由 🦁 图片库 / 音频库 / 视频库（nodes.py）提供，原来的 H3 三库已移除。

import os as _os

if _os.name == "nt":
    # Windows 上 aiohttp 的 sendfile (TransmitFile) 可能在响应头后卡住，
    # 导致 /view 和静态资源（媒体卡片）一直停在“上传中”。关掉 sendfile 走普通读写。
    try:
        import aiohttp.web_fileresponse as _fileresponse
        _fileresponse.NOSENDFILE = True
    except Exception:
        pass

# ── H3 主链节点（ID 保持 PixLionH3* 不变，仅内部标识）──────────────────────
from .nodes import (
    PixLionH3Resolution,
    PixLionH3,
    PixLionH3Loader,
    PixLionH3RemixLoader,
    PixLionH3ModelAdapter,
    PixLionH3LoraStack,
    PixLionH3Output,
    PixLionH3DurationCrop,
    PixLionH3PromptPreview,
)
from .production_pack import PixLionH3ProductionPackLoader
from .shot_prompts import PixLionH3ShotPrompts
from .production_continuation import PixLionH3ContinueOut
from .face_refine import PixLionH3FaceRefine
from .split_nodes import PixLionH3MediaBridge, PixLionH3Setup
from .dual_sample import PixLionH3SampleEnhancer1st, PixLionH3SampleEnhancer2nd
from .motion_transfer import PixLionH3MotionCollect, PixLionH3MotionSegment

# ── PixLion 自有节点 ────────────────────────────────────────────────────
from .llama_nodes import (
    NODE_CLASS_MAPPINGS as _LLAMA_NODES,
    NODE_DISPLAY_NAME_MAPPINGS as _LLAMA_NAMES,
)

NODE_CLASS_MAPPINGS = {
    "PixLionH3FaceRefine": PixLionH3FaceRefine,
    "PixLionH3Resolution": PixLionH3Resolution,
    "PixLionH3ProductionPackLoader": PixLionH3ProductionPackLoader,
    "PixLionH3ShotPrompts": PixLionH3ShotPrompts,
    "PixLionH3LoraStack": PixLionH3LoraStack,
    "PixLionH3Loader": PixLionH3Loader,
    "PixLionH3RemixLoader": PixLionH3RemixLoader,
    "PixLionH3ModelAdapter": PixLionH3ModelAdapter,
    "PixLionH3": PixLionH3,
    "PixLionH3MediaBridge": PixLionH3MediaBridge,
    "PixLionH3Setup": PixLionH3Setup,
    "PixLionH3ContinueOut": PixLionH3ContinueOut,
    "PixLionH3Output": PixLionH3Output,
    "PixLionH3DurationCrop": PixLionH3DurationCrop,
    "PixLionH3PromptPreview": PixLionH3PromptPreview,
    "PixLionH3SampleEnhancer1st": PixLionH3SampleEnhancer1st,
    "PixLionH3SampleEnhancer2nd": PixLionH3SampleEnhancer2nd,
    "PixLionH3MotionSegment": PixLionH3MotionSegment,
    "PixLionH3MotionCollect": PixLionH3MotionCollect,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "PixLionH3FaceRefine": "PixLion H3 Face Refine (Experimental)",
    "PixLionH3Resolution": "PixLion H3 Resolution",
    "PixLionH3ProductionPackLoader": "PixLion H3 Production Pack Loader",
    "PixLionH3ShotPrompts": "PixLion H3 分镜提示词",
    "PixLionH3LoraStack": "Load LoRA (Model Only)",
    "PixLionH3Loader": "PixLion H3 Loader",
    "PixLionH3RemixLoader": "PixLion H3 Remix Loader",
    "PixLionH3ModelAdapter": "PixLion H3 Model Adapter",
    "PixLionH3": "PixLion H3",
    "PixLionH3MediaBridge": "PixLion H3 Media Bridge（媒体桥接）",
    "PixLionH3Setup": "PixLion H3 Setup",
    "PixLionH3ContinueOut": "PixLion H3 接续合并",
    "PixLionH3Output": "PixLion H3 Output",
    "PixLionH3DurationCrop": "PixLion H3 Digital Human/MV Duration Crop",
    "PixLionH3PromptPreview": "PixLion H3 Prompt Preview",
    "PixLionH3SampleEnhancer1st": "PixLion H3 1st Sample Enhancer（一采）",
    "PixLionH3SampleEnhancer2nd": "PixLion H3 2nd Sample Enhancer（二采）",
    "PixLionH3MotionSegment": "PixLion H3 Motion Segment（动作迁移分段）",
    "PixLionH3MotionCollect": "PixLion H3 Motion Collect（动作迁移收束）",
}

NODE_CLASS_MAPPINGS.update(_LLAMA_NODES)
NODE_DISPLAY_NAME_MAPPINGS.update(_LLAMA_NAMES)

WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

# 本地模型依赖缺口提示（API 提示词模式不受影响）
from . import local_dependencies
import logging as _logging
_dep = local_dependencies.light_status()
if not _dep["gguf_installed"] or _dep["missing_transformers"]:
    _logging.info("[Easy H3] 本地模型依赖未完全安装。请到设置→Easy H3→本地模型→安装/修复依赖，"
                  "或运行节点目录内 install-local-llm.bat。API 提示词模式不受影响。")
