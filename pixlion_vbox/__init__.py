# PixLion-Vbox
# Vbox 工作流专用节点包：llama 智能对话 + Vbox 主链节点
# 从 PixLion-Toolbox / 独立 llama 本地对话插件 / 原主链插件合并而来，
# 节点 ID 统一为 PixLionVbox*（旧工作流需替换节点并重连）。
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

# ── Vbox 主链节点（ID 保持 PixLionVbox* 不变，仅内部标识）──────────────────────
from .nodes import (
    PixLionVboxResolution,
    PixLionVbox,
    PixLionVboxLoader,
    PixLionVboxRemixLoader,
    PixLionVboxModelAdapter,
    PixLionVboxLoraStack,
    PixLionVboxOutput,
    PixLionVboxDurationCrop,
    PixLionVboxPromptPreview,
)
from .production_pack import PixLionVboxProductionPackLoader
from .shot_prompts import PixLionVboxShotPrompts
from .production_continuation import PixLionVboxContinueOut
from .face_refine import PixLionVboxFaceRefine
from .split_nodes import PixLionVboxMediaBridge, PixLionVboxSetup
from .dual_sample import PixLionVboxSampleEnhancer1st, PixLionVboxSampleEnhancer2nd
from .motion_transfer import PixLionVboxMotionCollect, PixLionVboxMotionSegment

# ── PixLion 自有节点 ────────────────────────────────────────────────────
from .llama_nodes import (
    NODE_CLASS_MAPPINGS as _LLAMA_NODES,
    NODE_DISPLAY_NAME_MAPPINGS as _LLAMA_NAMES,
)

NODE_CLASS_MAPPINGS = {
    "PixLionVboxFaceRefine": PixLionVboxFaceRefine,
    "PixLionVboxResolution": PixLionVboxResolution,
    "PixLionVboxProductionPackLoader": PixLionVboxProductionPackLoader,
    "PixLionVboxShotPrompts": PixLionVboxShotPrompts,
    "PixLionVboxLoraStack": PixLionVboxLoraStack,
    "PixLionVboxLoader": PixLionVboxLoader,
    "PixLionVboxRemixLoader": PixLionVboxRemixLoader,
    "PixLionVboxModelAdapter": PixLionVboxModelAdapter,
    "PixLionVbox": PixLionVbox,
    "PixLionVboxMediaBridge": PixLionVboxMediaBridge,
    "PixLionVboxSetup": PixLionVboxSetup,
    "PixLionVboxContinueOut": PixLionVboxContinueOut,
    "PixLionVboxOutput": PixLionVboxOutput,
    "PixLionVboxDurationCrop": PixLionVboxDurationCrop,
    "PixLionVboxPromptPreview": PixLionVboxPromptPreview,
    "PixLionVboxSampleEnhancer1st": PixLionVboxSampleEnhancer1st,
    "PixLionVboxSampleEnhancer2nd": PixLionVboxSampleEnhancer2nd,
    "PixLionVboxMotionSegment": PixLionVboxMotionSegment,
    "PixLionVboxMotionCollect": PixLionVboxMotionCollect,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "PixLionVboxFaceRefine": "PixLion Vbox Face Refine (Experimental)",
    "PixLionVboxResolution": "PixLion Vbox Resolution",
    "PixLionVboxProductionPackLoader": "PixLion Vbox Production Pack Loader",
    "PixLionVboxShotPrompts": "PixLion Vbox 分镜提示词",
    "PixLionVboxLoraStack": "Load LoRA (Model Only)",
    "PixLionVboxLoader": "PixLion Vbox Loader",
    "PixLionVboxRemixLoader": "PixLion Vbox Remix Loader",
    "PixLionVboxModelAdapter": "PixLion Vbox Model Adapter",
    "PixLionVbox": "PixLion Vbox",
    "PixLionVboxMediaBridge": "PixLion Vbox Media Bridge（媒体桥接）",
    "PixLionVboxSetup": "PixLion Vbox Setup",
    "PixLionVboxContinueOut": "PixLion Vbox 接续合并",
    "PixLionVboxOutput": "PixLion Vbox Output",
    "PixLionVboxDurationCrop": "PixLion Vbox Digital Human/MV Duration Crop",
    "PixLionVboxPromptPreview": "PixLion Vbox Prompt Preview",
    "PixLionVboxSampleEnhancer1st": "PixLion Vbox 1st Sample Enhancer（一采）",
    "PixLionVboxSampleEnhancer2nd": "PixLion Vbox 2nd Sample Enhancer（二采）",
    "PixLionVboxMotionSegment": "PixLion Vbox Motion Segment（动作迁移分段）",
    "PixLionVboxMotionCollect": "PixLion Vbox Motion Collect（动作迁移收束）",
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
    _logging.info("[Vbox] 本地模型依赖未完全安装。请到设置→Vbox→本地模型→安装/修复依赖，"
                  "或运行节点目录内 install-local-llm.bat。API 提示词模式不受影响。")
