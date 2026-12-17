"""PixLion Vault（安装目录 PixLion-Vault）

H3 全家桶（合并后一套插件，节点 ID 全部保持原样）：

Vault 自有（🦁 PixLion Vault/素材 6 个 + 🦁 PixLion Vault/H3 1 个）
  🦁 素材库（上传 / 裁剪）              PixLionMediaBox
  🦁 图片库                            PixLionImageLibrary
  🦁 音频库                            PixLionAudioLibrary
  🦁 视频库                            PixLionVideoLibrary
  🦁 提示词（@素材）                    PixLionPrompt
  🦁 H3 生成条件（吃素材库）            PixLionMediaRefToVideo
  🦁 图片库转图像                       PixLionImagesToImage

H3 主链（🦁 PixLion Vault/H3，原 H3 主链节点整体并入 pixlion_pro_h3/ 子包）
  PixLion H3 主链 19 节点（PixLionH3*）
  😶‍🌫️llama智能对话（分类 🦁 PixLion Vault/llm）

素材库统一由 🦁 图片库 / 音频库 / 视频库 提供（旧的 H3三库 已移除，H3 主链同样接这三库），
素材库负责上传、裁剪时长，输出一个 PIXLION_MEDIA 素材库包；
提示词节点吃素材库拿编号表，把 @图1 / @视频1 / @视频1原声 / @音频1 编译成
<Picture i> / <Video k> / <Audio j>，输出一段 STRING；
生成条件节点把素材库 + 提示词 + clip/vae/宽高帧数 转成 MiniMax H3 的正向条件与音视频潜空间。
"""

from .nodes import (
    PixLionAudioLibrary,
    PixLionImageLibrary,
    PixLionImagesToImage,
    PixLionMediaBox,
    PixLionMediaRefToVideo,
    PixLionPrompt,
    PixLionVideoLibrary,
)

#: 当前版本，和 pyproject.toml 的 version 保持一致（打包脚本会核对）
__version__ = "0.3.10"

WEB_DIRECTORY = "./web"

NODE_CLASS_MAPPINGS = {
    "PixLionMediaBox": PixLionMediaBox,
    "PixLionImageLibrary": PixLionImageLibrary,
    "PixLionAudioLibrary": PixLionAudioLibrary,
    "PixLionVideoLibrary": PixLionVideoLibrary,
    "PixLionPrompt": PixLionPrompt,
    "PixLionMediaRefToVideo": PixLionMediaRefToVideo,
    "PixLionImagesToImage": PixLionImagesToImage,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "PixLionMediaBox": "🦁 素材库",
    "PixLionImageLibrary": "🦁 图片库",
    "PixLionAudioLibrary": "🦁 音频库",
    "PixLionVideoLibrary": "🦁 视频库",
    "PixLionPrompt": "🦁 提示词（@素材）",
    "PixLionMediaRefToVideo": "🦁 H3 生成条件（吃素材库）",
    "PixLionImagesToImage": "🦁 图片库转图像",
}

# ── Pro-H3 并入 ────────────────────────────────────────────────────────
# 原独立 H3 主链插件已整体迁入 ./pixlion_pro_h3/，
# 节点 ID（PixLionH3* / PixLionH3LlamaChat）原样保留，
# 旧工作流不需要改线；分类统一为 🦁 PixLion Vault/H3。
from .pixlion_pro_h3 import (  # noqa: E402
    NODE_CLASS_MAPPINGS as _PRO_H3_NODES,
    NODE_DISPLAY_NAME_MAPPINGS as _PRO_H3_NAMES,
)

NODE_CLASS_MAPPINGS.update(_PRO_H3_NODES)
NODE_DISPLAY_NAME_MAPPINGS.update(_PRO_H3_NAMES)

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY", "__version__"]
