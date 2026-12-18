# PixLion Vbox

> 本包已并入 `PixLion Vault`（目录 `comfyui/custom_nodes/PixLion-Vault/pixlion_vbox/`），分类为 `🦁 PixLion Vault/Vbox`（llama 节点归 `🦁 PixLion Vault/llm`，素材库统一由根目录的 `🦁 PixLion Vault/素材` 提供），不再作为独立插件安装。

Vbox 工作流专用 ComfyUI 节点包，把原来分散在多个插件里的节点收拢到一处。内含 PixLion Vbox 主链全家桶（19 个节点）+ `😶‍🌫️llama智能对话`，共 **20 个节点**。**节点 ID 已统一为 `PixLionVbox*`，旧版工作流需替换节点/重连后重新保存。**

| 类别 | 节点 ID | 来源 |
|---|---|---|
| 😶‍🌫️ `PixLionVboxLlamaChat` | 😶‍🌫️llama智能对话 | 独立 llama 本地对话插件的对话实现副本 |
| 🦁 `PixLionVbox*` ×19 | Vbox 主链全家桶 | 原独立主链插件并入 |

原来的 `🖼️ H3图片库 / 🎵 H3音频库 / 🎬 H3视频库` 已移除，避免与 Vault 的 `🦁 图片库 / 🦁 音频库 / 🦁 视频库` 重复。Vbox 主链与 llama 对话的 `PIXLION_MEDIA` 口都同时兼容 Vault 素材包（`refs / keyframes`）与旧 bundle 格式（见 `media_bundle.py`）。

> **并入说明**：Vbox 主链的 19 个节点（主采样器 / Loader / Remix / Media / Media Bridge / Setup / LoRA Stack / Output / Duration Crop / Prompt Preview / Face Refine / Production Pack / Shot Prompts / 接续合并 / 一采二采 Enhancer / Motion Segment+Collect 等）并入本包，节点 ID（`PixLionVbox*`）、显示名、后端路由 `/pixlion_easy_vbox/*`、前端资源统一为 PixLion 命名。原独立的旧主链插件请停用，避免重复注册。

## 节点说明

### 😶‍🌫️llama智能对话
- 旧的 8 图 + 2 视频 + 2 音频共 12 个分散素材口已全部移除；素材从 `🖼️图片库 / 🎵音频库 / 🎬视频库` 三个可选口输入（接 `🦁 图片库 / 🦁 音频库 / 🦁 视频库` 或 `🦁 素材库` 均可）
- 与原 `PixLion_LlamaChat` 的推理逻辑一致；原插件保持原样，继续使用分散素材口的其他 3 个工作流不受影响
- 节点 ID 独立，不会与原插件重复注册

### PixLion Vbox Setup
- `h3_media` 可接 `🦁 图片库` 的「图片库」输出（也兼容 `PixLion Vbox Media` / `Media Bridge` / `🦁 素材库`）；`🎵音频库` / `🎬视频库` 接 `🦁 音频库` / `🦁 视频库`
- 节点内的 `@` 菜单读取所接素材库的 `media_data`，按固定槽位编号（图片 1-9 / 视频 10-12 / 音频 13-15）

## 依赖

`llama_cpp`、`torch`、`numpy`、`Pillow`、`folder_paths`、`comfy`、`gguf_layers`、`cqdm`（后两者已随包附带）。PixLion部分另需 `transformers>=4.51`、`accelerate`、`safetensors`、`sentencepiece`、`imageio-ffmpeg`（详见 `requirements.txt`；本地 LLM 提示词优化是可选功能，缺依赖不影响 API 模式和主采样）。

## 安装

已随 `PixLion Vault`（安装目录 `custom_nodes/PixLion-Vault`）一并安装，无需单独放置。
