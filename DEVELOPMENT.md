# PixLion-Vault 开发文档

- 适用版本：`v0.3.1`（插件名 `PixLion-Vault`；编号规则见 `CHANGELOG.md`）
- 源码目录：`H:\workbuddy\GitHub\PixLion-Vault`
- 当前安装位置：`D:\AI\ComfyUI-Pro2.3\ComfyUI\custom_nodes\PixLion-Vault`（目录联接）
- 目标环境：ComfyUI `0.45.3` / Python `3.13`（插件自身要求 Python `>=3.10`）
- 最后更新：2026-12-10

---

## 0. 30 秒了解

这是一个**单插件包、三节点**的 ComfyUI 扩展：

1. `🦁 素材库`：负责上传、拖拽、裁剪时长，输出一个 `PIXLION_MEDIA` 素材库。
   面板按 **图片 / 音频 / 视频** 三分区，顶部可切两种模式。
2. `🦁 提示词`：吃素材库（拿到编号表），大号文本框写提示词，`@` 菜单带缩略图，
   输出编译好的 `STRING`。
3. `🦁 Vbox 生成条件`：吃素材库 + 提示词，按 `mode` 分派到官方
   `MiniMaxH3ImageToVideo`（图生/首尾帧）或 `MiniMaxH3ReferenceToVideo`（参考生视频），
   输出正向条件与音视频潜空间。

连线是 DAG（litegraph 不允许成环）：

```
素材库 ─┬──────────────────→ 生成条件(media)
        └→ 提示词(media) ───→ 生成条件(prompt)
```

两种模式覆盖了原本需要四五个按钮才能表达的用法：

| 想做的 | 选什么 |
|---|---|
| 文生视频 | 图生 / 首尾帧 + 0 图 |
| 图生视频 | 图生 / 首尾帧 + 1 图 |
| 首尾帧 | 图生 / 首尾帧 + 2 图 |
| 参考生视频 | 参考生视频 + 任意组合 |
| 数字人 | 参考生视频 + 1 图 + 1 音频 |

它替代 MiniMax Vbox 工作流里散落的 `7 × LoadImage + 3 × LoadAudio + 提示词节点 + 条件节点`，把素材入口收成一个面板，节点之间只连一根线。

> 命名说明：当前仓库里**没有**独立的 `Vbox` 插件或目录。口头说的 “Vbox” 如果指 Vbox 生成条件，对应类名是 `PixLionMediaRefToVideo`；如果确实要拆成独立插件包，见第 12.5 节。

---

## 1. 目标与边界

### 1.1 这个插件负责

- 图片 / 视频 / 音频的上传与落盘
- 视频、音频的区间裁剪（不生成中间文件）
- 把 `@图1` / `@视频1` / `@视频1原声` / `@音频1` 编译成 H3 认识的 `<Picture i>` / `<Video k>` / `<Audio j>`
- 解码参考素材，组装 `MiniMaxH3ReferenceToVideo` 需要的四组 `ref_*`
- 面板与工作流存档的同步

### 1.2 不负责

- 采样、解码生成结果、保存视频
- 模型 / VAE / CLIP 的加载
- 其他模型（Wan、LTX 等）的生成条件
- 音频波形绘制（当前未做）

### 1.3 设计约束（改代码前务必遵守）

- **不要把两个节点合并回一个**。用户明确要求拆分：素材库可独立摆位、一个工作流可放多个互不干扰。
- **调官方节点必须关键字传参**。`MiniMaxH3ReferenceToVideo.execute` 的 `prompt` 在第 2 位，按位置传会串位。
- **原生 widget 只当序列化载体**。界面一律用 DOM 面板，不碰 `onSerialize`。
- **前后端编号逻辑必须同步**。`prompt_compile.py` 与 `pixlion_media_loader.js` 各有一份编号实现，改一处必须改另一处。
- **上传路由只在启动时挂载**。新增/修改路由后必须重启 ComfyUI，热重载不补挂。

---

## 2. 运行环境

| 项 | 要求 / 当前值 |
|---|---|
| ComfyUI | `>= 0.44`（内置 `comfy_extras/nodes_minimax_h3.py`）；当前 `0.45.3` |
| Python | `>= 3.10`；当前整合包 `3.13` |
| 依赖 | 零新增。`av` / `Pillow` / `numpy` / `torch` 都用 ComfyUI 自带环境 |
| 显存 | 由官方 H3 参考节点决定，本插件只多做一次参考素材解码 |
| 浏览器 | 需要支持 ES modules、`addDOMWidget` 的新版 ComfyUI 前端 |

验证当前环境：

```bash
D:/AI/ComfyUI-Pro2.3/python/python.exe -c "import torch, av; print(torch.__version__, av.__version__)"
```

---

## 3. 架构与数据流

```text
┌──────────────────────────── ComfyUI 前端 ────────────────────────────┐
│  🦁 素材库节点                                                        │
│  DOM 面板（上传 / 卡片 / 裁剪 / @菜单）                               │
│      │ 写值                                                          │
│      ├──> 原生 widget `prompt`       （STRING，隐藏）                 │
│      └──> 原生 widget `media_data`   （JSON 字符串，隐藏）            │
└──────┼───────────────────────────────────────────────────────────────┘
       │ POST /pixlion/media/upload
       ▼
┌──────────────────────────── 后端 ────────────────────────────────────┐
│  media_io.py                                                         │
│   ├─ 落盘 input/pixlion_media/<时间戳>_<随机>_<安全文件名>.<ext>      │
│   ├─ probe_media() 读宽高 / 时长 / 帧率 / 是否有音轨                  │
│   └─ 返回 JSON 给前端                                                │
│                                                                      │
│  PixLionMediaBox.execute()                                           │
│   ├─ parse_media_data(media_data)                                    │
│   ├─ _check_limits()  9 图 / 3 视频 / 3 音频                          │
│   ├─ compile_prompt()  @素材 -> <Picture i>/<Video k>/<Audio j>       │
│   ├─ build_references() 解码成 ref_images/ref_videos/...             │
│   └─ 输出 素材库(dict) + 编译提示词(STRING)                           │
└──────┬───────────────────────────────────────────────────────────────┘
       │ PIXLION_MEDIA（自定义 socket，Python 侧就是 dict）
       ▼
┌──────────────────────────── 后端 ────────────────────────────────────┐
│  PixLionMediaRefToVideo.execute()                                    │
│   ├─ 校验 media 是否接上                                             │
│   ├─ 取 pack["prompt"] 与 pack["refs"]                               │
│   └─ MiniMaxH3ReferenceToVideo.execute(                              │
│          clip=, prompt=, width=, height=, length=,                   │
│          ref_image_size=, vae=, audio_vae=, **refs)                  │
│       -> 正向条件 / 音视频潜空间 / 编译提示词                         │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.1 为什么拆两个节点

- 素材库不依赖 `clip/vae`，可以在 CPU 实例上单独跑、单独预览。
- 条件节点保持精简，贴采样器原位；以后换模型只替换条件节点，素材框复用。
- 多个素材库可以共存，各自输出独立素材库。

### 3.2 为什么用自定义类型

ComfyUI 没有“任意 JSON 数据”的通用线缆。插件声明 `MediaPack = io.Custom("PIXLION_MEDIA")`，两个节点用同名类型连接，实际传的是 Python `dict`（不序列化、不落盘）。Impact Pack 的 `PIPE` 是同一套路。

---

## 4. 目录与文件职责

```text
PixLion-Vault/
├── __init__.py              节点注册、WEB_DIRECTORY
├── nodes.py                 三个 V3 schema、素材校验、解码调度
├── media_io.py              3 条 HTTP 路由、探测、裁剪解码、缩略图
├── prompt_compile.py        @素材 -> H3 标签、两种模式的编译分支
├── web/js/pixlion_media_loader.js   素材库 DOM 面板（三分区 + 模式切换）
├── web/js/pixlion_prompt.js         提示词 DOM 面板（大文本框 + 带缩略图的 @ 菜单）
├── README.md                使用说明（给使用者）
├── DEVELOPMENT.md           本文件（给开发者）
├── pyproject.toml           包元数据 / 版本号
├── requirements.txt         说明“零新增依赖”
├── dev/                     开发脚本，不随安装包发布
│   ├── _local_test.py       后端三节点链路自测（含两种模式）
│   ├── _verify_package.py   安装包自检
│   ├── _ui_preview.py       把真实前端 JS 塞进假 ComfyUI 环境，离线看面板长什么样
│   ├── package.py           打安装包 + 交接包到 ../PixLion-Packages/（只留最新版）
│   ├── snapshot.py          打开发快照到 .workbuddy/archive/
│   ├── make_workflow_variant.py  生成工作流副本
│   └── make_e2e_media.py    用 PyAV 造测试素材
├── web/                     前端资源
└── .workbuddy/              项目记忆与快照（不要删）
```

**运行时只加载**：`__init__.py`、`nodes.py`、`media_io.py`、`prompt_compile.py`、`web/`。
`dev/`、`.workbuddy/` 不参与节点运行；打包产物统一放在外部 `../PixLion-Packages/`（只放最新版，旧版归档到 `../PixLion_Backup_20261215/old_packages/`）。

---

## 5. 数据契约

### 5.1 `media_data`（前端 -> 后端的素材清单）

`media_data` 是一个**字符串形式的 JSON**，由前端维护。结构：

```json
{
  "version": 1,
  "items": [
    {
      "id": "m_1730000000000_ab12c",
      "kind": "image",
      "file": "pixlion_media/1730000000000_ab12cd_photo.png",
      "name": "photo.png",
      "duration": 0,
      "start": 0,
      "end": 0,
      "keepAudio": false,
      "hasAudio": false,
      "width": 512,
      "height": 512
    },
    {
      "id": "m_1730000000001_de34f",
      "kind": "video",
      "file": "pixlion_media/1730000000001_de34ff_walk.mp4",
      "name": "walk.mp4",
      "duration": 4.02,
      "start": 1.5,
      "end": 3.5,
      "keepAudio": true,
      "hasAudio": true,
      "width": 1280,
      "height": 720
    },
    {
      "id": "m_1730000000002_gh56i",
      "kind": "audio",
      "file": "pixlion_media/1730000000002_gh56ii_voice.wav",
      "name": "voice.wav",
      "duration": 3.0,
      "start": 0.5,
      "end": 2.0,
      "keepAudio": false,
      "hasAudio": true,
      "width": 0,
      "height": 0
    }
  ]
}
```

字段说明：

| 字段 | 说明 |
|---|---|
| `id` | 前端生成，仅用于同一节点内定位；后端不依赖它做编号 |
| `kind` | `image` / `video` / `audio` |
| `file` | **相对 `input/` 的路径**，固定 `pixlion_media/<stored_name>` |
| `name` | 原始文件名，只用于展示与素材清单 |
| `duration` | 秒；图片为 0 |
| `start` / `end` | 裁剪区间；图片固定 0；`end=0` 时后端回退到 `duration` |
| `keepAudio` | 视频是否把原声作为 `<Audio>` 参考；仅视频有意义 |
| `hasAudio` | 视频/音频是否有音轨；前端上传时由返回的 `has_audio` 写入 |
| `width` / `height` | 展示用；音频为 0 |

后端 `parse_media_data()` 会做归一化：

- 非 JSON -> 抛“素材数据损坏”
- 非法 `kind` 或空 `file` -> 跳过
- `start` / `end` 夹到 `[0, duration]`，并保证 `end >= start + 0.05`
- 图片强制 `duration=start=end=0`
- 视频缺 `hasAudio` 时用 PyAV 探测一次

### 5.2 素材库（后端内部，不落盘）

```python
{
  "version": 3,
  "mode": "reference",                        # "image" | "reference"
  "mode_label": "参考生视频",
  "prompt": "<Picture 1> 的女孩 ...",          # 编译后的权威提示词（旧路径）
  "prompt_source": "local",                   # "local" | "external"（提示词是框里写的还是外部节点来的）
  "legend": "<Picture 1> = photo.png\n...",   # 素材对照表（图生模式为空串）
  "counters": {"image": 1, "video": 1, "audio": 2},
  "roles": {},                                # 仅图生模式：{item_id: "首帧"/"尾帧"}
  "items": [                                  # 注意带 id / keepAudio / hasAudio
    {"id": "m_1", "name": "...", "kind": "video", "start": 0.0, "end": 2.0,
     "keepAudio": true, "hasAudio": true}
  ],

  # 两种模式各填一个，另一个是空 dict
  "refs": {                                   # reference 模式
    "ref_images":       {"ref_image_0": torch.Tensor},
    "ref_videos":       {"ref_video_0": torch.Tensor},
    "ref_video_audios": {"ref_video_audio_0": {"waveform": ..., "sample_rate": 32000}},
    "ref_audios":       {"ref_audio_0": {"waveform": ..., "sample_rate": 32000}}
  },
  "keyframes": {}                             # image 模式：{"first_frame": Tensor|None, "last_frame": Tensor|None}
}
```

注意 `refs` 的键是 **0 基**，而提示词标签是 **1 基**，不要混。

`version` 从 2 升到 3 只多带了 `items[].id` / `keepAudio` / `hasAudio`。
**这三样是给提示词节点用的**：它拿不到素材张量，只能靠 items 复原出和素材库
完全一致的编号表（`tag_map` 要用 `id` 找素材、用 `keepAudio + hasAudio` 决定
视频原声占不占 `<Audio j>`）。少一个字段，`<Audio 2>` 就可能变成 `<Audio 1>`。

旧工作流里的包没有 `mode`，`normalize_mode(None)` 会回落成 `reference`，
所以老工作流打开后行为不变，不需要迁移。

### 5.3 节点契约

#### `PixLionMediaBox`（🦁 素材库）

| 方向 | 名称 | 类型 | 默认 / 说明 |
|---|---|---|---|
| 输入 | `prompt_text` | STRING（**纯 socket**） | 可选；接了外部文本节点就以它为准，`force_input=True` |
| 输入 | `mode` | COMBO | `图生 / 首尾帧` / `参考生视频`，默认后者；决定调哪个内置节点 |
| 输入 | `video_max_edge` | INT | 1280；参考视频解码最长边上限 256~2048 |
| 输入 | `append_legend` | BOOLEAN | false；是否把素材对照表追加到提示词 |
| 输入 | `prompt` | STRING(multiline) | 提示词正文；支持 `@` |
| 输入 | `media_data` | STRING(multiline) | 前端维护的 JSON，默认 `[]` |
| 输出 | `素材库` | `PIXLION_MEDIA` | 素材库 dict |
| 输出 | `提示词` | STRING | 编译后的提示词（方便接文本预览） |

> **`mode` 必须是 widget 里的第一项**：前端把这个原生 widget 隐藏后按名字取值，
> 但 ComfyUI 的 `widgets_values` 是按顺序存的，插队在中间会让旧工作流错位。
> `prompt_text` 敢插在 `mode` 前面，是因为 `force_input=True` 让它变成只占插槽、
> 不写 `widgets_values` 的纯 socket —— 校验脚本里用
> `[i for i in inputs if not i.force_input]` 过滤后才是真正的 widget 顺序。

`prompt_text` 与 `prompt` 的优先级只有一条规则：**外部非空则用外部**，源码在
`execute()` 里：

```python
external = str(prompt_text or "").strip()
source = external or str(prompt or "")
compiled, legend = compile_prompt(source, items, append_legend=append_legend, mode=mode_key)
```

前端通过 `node.inputs.find(i => i.name === "prompt_text")?.link` 判断有没有接线，
据此把文本框设成只读（见 7.8）。

#### `PixLionPrompt`（🦁 提示词）

| 方向 | 名称 | 类型 | 说明 |
|---|---|---|---|
| 输入 | `media` | `PIXLION_MEDIA` | 可选；接素材库，用来复现编号表。不接只能写纯文本 |
| 输入 | `append_legend` | BOOLEAN | false；是否追加「标签 = 文件名」对照表 |
| 输入 | `prompt` | STRING(multiline) | 提示词正文；支持 `@图1` / `@视频1` / `@视频1原声` / `@音频1` |
| 输出 | `提示词` | STRING | 编译后的提示词，接生成条件的 `prompt` |

```python
pack = media if isinstance(media, dict) else {}
items = pack.get("items") or []
mode_key = normalize_mode(pack.get("mode"))
if not pack:
    if MENTION_RE.search(source):   # 没有编号表就不能 @
        raise ValueError("提示词里用了 @ 引用，但这个节点没接素材库 …")
    compiled = source.strip() or "生成一段自然连贯的视频。"
else:
    compiled, legend = compile_prompt(source, items, append_legend=..., mode=mode_key)
```

**为什么它不能接回素材库的 `prompt_text`**：`素材库 → 提示词 → 素材库` 是环，
litegraph 的 `connect` 会直接拒绝。所以方向只能是「吃素材库、喂生成条件」。

#### `PixLionMediaRefToVideo`（🦁 Vbox 生成条件）

| 方向 | 名称 | 类型 | 说明 |
|---|---|---|---|
| 输入 | `prompt` | STRING（**纯 socket**） | 可选；接提示词节点的输出，`force_input=True` |
| 输入 | `clip` | CLIP | 必填 |
| 输入 | `vae` | VAE | 可选；**图生模式必填**（首尾帧要编码成 latent） |
| 输入 | `audio_vae` | VAE | 可选；音频 VAE |
| 输入 | `width` / `height` | INT | 默认 1344 × 768 |
| 输入 | `length` | INT | 默认 124 帧 @24fps；官方会向上对齐到 `17k+5` |
| 输入 | `ref_image_size` | COMBO | `match` / `max`；仅参考模式生效 |
| 输入 | `media` | `PIXLION_MEDIA` | 可选；必须接素材库，否则中文报错 |
| 输出 | `正向条件` | CONDITIONING | 接 `BasicGuider` 的 positive |
| 输出 | `音视频潜空间` | LATENT | 接 `SamplerCustomAdvanced` 的 latent_image |
| 输出 | `编译提示词` | STRING | 可选，接文本预览 / 日志 |

提示词优先级：

```python
external = str(prompt or "").strip()
prompt_text = external or str(media.get("prompt") or "")   # 旧工作流内联的那份兜底
```

`prompt` 是 `force_input`，所以生成条件节点的 `widgets_values` 仍然是
`[width, height, length, ref_image_size]` 四项，旧工作流参数位置不变。

### 5.4 H3 标签编号规则

官方 tokenizer 按**呈现顺序**编号，三类各自从 1 开始：

1. 先所有参考图：`<Picture 1>`、`<Picture 2>` …
2. 再逐个参考视频：`<Video 1>`、`<Video 2>` …
   - 如果该视频保留原声，它的 `<Audio j>` 会在 `<Video k>` **之前**占号
3. 最后独立音频：`<Audio j>` …

例子：素材顺序为「图1、视频1（带原声）、独立音频1」：

| 素材 | 标签 |
|---|---|
| 图1 | `<Picture 1>` |
| 视频1 | `<Video 1>` |
| 视频1 原声 | `<Audio 1>` |
| 独立音频1 | `<Audio 2>` |

所以前端 chip 和 `@` 菜单必须显示**真实编号**，不能按“第几个音频文件”数。

`@` 支持写法：

```text
@图1  @图片1  @pic1  @image1
@视频1  @video1
@视频1原声  @原声1
@音频1  @audio1  @独立音频1
```

引用不存在的素材会抛中文错误，不会静默透传。

### 5.5 两种模式的分派规则

模式不是 UI 上的装饰，它决定 `PixLionMediaRefToVideo` 调哪个内置节点：

| 模式 key | 下拉文案 | 内置节点 | 素材怎么用 | prompt 里有什么 |
|---|---|---|---|---|
| `image` | 图生 / 首尾帧 | `MiniMaxH3ImageToVideo` | 只认**首帧 + 尾帧两张**：按 `items[].role` 挑（没标就回落前两张）；0 图就是纯文生；视频/音频一律忽略、不解码 | **没有** `<Picture>` 标签；`@图1/@图2` 换成「首帧 / 尾帧」两个词 |
| `reference` | 参考生视频 | `MiniMaxH3ReferenceToVideo` | 图 / 视频 / 音频全部解码成 `ref_*` | 按 5.4 的规则换成 `<Picture i>` / `<Video k>` / `<Audio j>` |

几条硬约束：

- **图生模式必须接 `vae`**。首帧尾帧要 `vae.encode()` 成 latent 才能塞进
  `minimax_keyframes`；不接就抛中文错误，不会静默降级成文生。
- **图生模式不拦上限**。超过 2 张图不报错，不参与的那几张缩略图变暗、左上角只留一个「＋」，
  点一下就能把它换成首帧或尾帧（见 7.10）。
- **图生模式引用 `@视频` / `@音频` 直接报错**。这类素材在该模式下根本没解码，
  让它静默变成空引用只会得到一张莫名其妙的图。
- **切模式不删素材**。`media_data` 原样保留，只是图生模式不去解码它们；
  切回参考模式立刻可用。这一点和 PixLion Vbox 的做法一致（置灰而非删除）。

为什么只有两个模式，没有把「文生视频 / 图生视频 / 首尾帧 / 数字人」摊成五个按钮：
那五种说法对应的是**素材组合**，不是不同的代码路径。

| 想做的事 | 实际配置 |
|---|---|
| 文生视频 | `image` + 0 图 |
| 图生视频 | `image` + 1 图（当首帧） |
| 首尾帧 | `image` + 2 图 |
| 参考生视频 | `reference` + 任意组合 |
| 数字人 | `reference` + 1 图 + 1 音频 |

摆五个按钮会有三个按钮落到完全相同的参数组合上，用户反而要猜「我现在该点哪个」。

### 5.6 数字人怎么搭

不需要额外节点，`reference` 模式下：

1. 图片区放 1 张人物正面图
2. 音频区放 1 条人声
3. 提示词写 `参考 @图1 的人物形象和 @音频1 的音色，人物正对镜头说话`

编号会编译成 `<Picture 1>` 和 `<Audio 1>`，正好是 ref2va 认的数字人输入形式。

---

## 6. 后端实现

### 6.1 HTTP 路由

`media_io.py` 在模块导入时调用 `register_routes()`，挂到 `PromptServer.instance.routes`：

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/pixlion/media/upload` | 上传素材 |
| GET | `/pixlion/media/thumb` | 取缩略图（JPEG） |
| GET | `/pixlion/media/probe` | 重新探测素材信息 |

#### 上传

```http
POST /pixlion/media/upload
Content-Type: multipart/form-data

file=<二进制>
kind=video        # 前端会带，但后端以文件后缀为准
```

成功 200：

```json
{
  "file": "pixlion_media/1730000000000_ab12cd_walk.mp4",
  "name": "walk.mp4",
  "size": 1234567,
  "kind": "video",
  "width": 1280,
  "height": 720,
  "duration": 4.02,
  "fps": 30.0,
  "has_audio": true,
  "sample_rate": 0,
  "channels": 0
}
```

失败 400：`{"error": "中文错误"}`。

要点：

- 文件名会被重写为 `<毫秒时间戳>_<6位随机hex>_<安全文件名>.<ext>`，防碰撞与路径注入。
- 上传先写临时目标，失败/超限会 `unlink` 掉，不留半截文件。
- 单文件上限：图片 40 MB、视频 800 MB、音频 200 MB。
- 支持后缀：
  - 图片：`jpg/jpeg/png/webp/bmp/tif/tiff`
  - 视频：`mp4/mov/mkv/webm/avi/m4v`
  - 音频：`wav/mp3/m4a/aac/flac/ogg/opus`
- 上传返回的是 **snake_case** `has_audio`，前端写入 `media_data` 时转成 camelCase `hasAudio`。

#### 缩略图

```http
GET /pixlion/media/thumb?file=pixlion_media/xxx.mp4&kind=video&t=1.5
```

- 图片：缩到 320 长边，JPEG 质量 82。
- 视频：`seek(t)` 后取第一帧。
- 音频：返回 404（前端用 🎵 占位）。
- 成功返回 `image/jpeg`，`Cache-Control: max-age=3600`；失败返回 JSON 404。

#### 探测

```http
GET /pixlion/media/probe?file=pixlion_media/xxx.wav
```

返回 `{file, kind, width, height, duration, fps, has_audio, sample_rate, channels}`。

### 6.2 路径安全

`resolve_media()` 做两层校验：

1. 相对路径拼到 `folder_paths.get_input_directory()` 后 `resolve()`；
2. `os.path.commonpath([input_root, candidate]) == input_root`，否则抛“素材路径越界”。

因此 `../main.py` 会被拦。文件不存在时抛“素材已不存在”，提示重新上传。

### 6.3 解码与裁剪

#### 图片

`load_image()`：

- `PIL` 打开 -> `RGB`
- 可选 `max_edge` 缩放（当前 `build_references` 不传，保留原图分辨率）
- 归一化到 `[0,1]`，返回 `[1, H, W, 3]` float 张量

#### 视频

`load_video()`：

- `container.seek(start, backward=True)` 先跳到起点，避免从 0 解码长视频
- 逐帧过滤 `frame.time`，到 `end` 停止
- 按最长边 `max_edge` 等比缩放，宽高取偶数
- **重采样到 24fps**：对每个目标时刻选最近的一帧
- 输出 `[T, H, W, 3]` float 张量，`T` 上限约 `15 × 24`
- 少于 5 帧直接抛中文错误

#### 音频

`load_audio()`：

- PyAV 解码，`AudioResampler(format="fltp", layout="stereo", rate=32000)`
- 先解完整段，再按 `[start, end)` 切样本
- 返回 `{"waveform": [1, 2, N], "sample_rate": 32000}`

> 已知代价：即使只裁一小段，也会先解码整段音频。长音频会慢/吃内存。改进方式见 12.4。

### 6.4 调官方节点

```python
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
```

- **全部关键字传参**，因为 `prompt` 在签名第 2 位。
- `refs` 固定四个字典：`ref_images` / `ref_videos` / `ref_video_audios` / `ref_audios`。
- 返回值取 `result.result[0]`（正向条件）与 `result.result[1]`（潜空间）。
- 没有内置节点时抛“需要 v0.44+”，不崩栈。

---

## 7. 前端实现

文件：`web/js/pixlion_media_loader.js`

### 7.1 注册方式

```js
app.registerExtension({
  name: "PixLion.MediaBox",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "PixLionMediaBox") return;
    // hook onNodeCreated / onConfigure / onRemoved / onExecuted
  },
});
```

### 7.2 原生 widget 隐藏

五个原生 widget 全部 `computeSize = () => [0, -4]`、`hidden = true`：

- `mode`：模式下拉（序列化载体，值是中文文案）
- `prompt`：提示词正文（序列化载体）
- `media_data`：素材 JSON（序列化载体）
- `video_max_edge`：长边上限（序列化载体）
- `append_legend`：是否追加素材清单（序列化载体）

> `prompt_text` **不在这个列表里**：它是 `force_input=True` 的纯 socket，
> 根本没有 widget 对象，`getWidget(node, "prompt_text")` 永远返回 `undefined`。

数据面板用 `addDOMWidget("pixlion_media_ui", ...)` 接管显示：

- `serialize: false`
- `getMinHeight: () => this._pixlionUI?._uiHeight || 620`（`UI_HEIGHT`，会随提示词框长高）
- `computeSize: (width) => [width, (_uiHeight || UI_HEIGHT) + 8]`
- 节点最小尺寸 `520 × 666`（提示词框拖高后在此基础上加增量）

因此保存 / 读取 / 复制粘贴 / 撤销 / 导出 API 全部由 ComfyUI 处理，不需要自己写 `onSerialize`。

### 7.3 状态同步

- `readState()`：从 `media_data` 解析 items，从 `prompt` 读提示词，从 `mode` 读模式（中文文案 → 内部 key，认不出就回落 `reference`），从两个选项 widget 读值，从 `node.properties.pixlionPromptHeight` 恢复提示词框高度；`onNodeCreated` 与 `onConfigure` 各调一次，末尾跟一次 `syncPromptSource()`。
- `save()`：**立即**把 `{version:1, items}` 写回 `media_data`，只把画布重绘节流 90ms。保证“刚改完就保存工作流”不丢数据。
- `saveMode()`：模式切换时把中文文案写回 `mode` widget。
- `writePrompt()`：textarea 输入实时写回 `prompt` widget。
- `syncPromptSource()`：看 `prompt_text` 的 `link` 决定文本框只读 / 橙色标记显隐，见 7.8。
- `syncLegacyPrompt()`：`prompt` widget 非空才把提示词块露出来（旧工作流），否则显示「请用提示词节点」。
- `onExecuted(message)`：读 `compiled_prompt` / `summary` / `mode`，回显编译结果；如果后端报的模式和本地不一致就跟着切。

### 7.4 三分区布局

```
.pl-root
├── .pl-head        品牌 + 总计数
├── .pl-modebar     .pl-seg（两个模式按钮）+ 当前后端节点名
├── .pl-msg         上传结果 / 报错
├── .pl-opts        长边上限、追加素材清单
├── .pl-sections    整体滚动容器（overflow-y:auto）
│   ├── .pl-sec[data-kind=image]   🖼 图片   grid 自动列（卡片宽度跟面板走），左上角首尾帧角标
│   ├── .pl-sec[data-kind=audio]   🎵 音频   横排卡片 + 裁剪面板
│   └── .pl-sec[data-kind=video]   🎬 视频   横排卡片 + 裁剪面板
├── .pl-note        一句话去向提示（旧版内联提示词时变成橙色提醒）
└── .pl-prompt      提示词块（**默认 hidden**，只有旧工作流 prompt 非空时才露出来）
    └── textarea + .pl-grip + @ 菜单 + chips + 编译回显
```

> `hidden` 属性对 `.pl-prompt` **曾经不生效**：它自己的 `display:flex` 是作者样式，
> 优先级高于 UA 的 `[hidden]{display:none}`。现在每个面板都显式写了
> `.pl-root [hidden] { display:none !important; }`，新增块时别忘了这条。

分区顺序固定 **图片 → 音频 → 视频**（`SECTION_ORDER`），与用户要求一致。

几个必须知道的样式约束：

- `.pl-sec { flex: 1 0 auto; }`。**能长不能压**：内容一多分区被压扁会让标题和内容重叠，
  所以增长因子 1、收缩因子 0；多余高度由三个分区均分（节点拉高时看得出边框一起长）。
  溢出仍由 `.pl-sections` 滚动兜底。
- 图片区是 `grid` 不是 `flex-wrap`：
  `grid-template-columns: repeat(auto-fill, minmax(min(25%, 150px), 1fr))`，
  缩略图 `width:100%` + `aspect-ratio:4/3` —— 节点拉宽时卡片跟着变宽（4~6 列），
  不会永远是一堆 92px 小卡贴在左边。`.pl-empty-sm` 在 grid 里要 `grid-column:1/-1`。
- 图生模式下不参与的分区加 `.pl-sec.off`：整块降透明 + `pointer-events:none` + 轻度灰度，
  **DOM 不删除**，切回参考模式立刻恢复。
- 颜色一律用 `rgba(128,128,128,.xx)` 这种中性色，避免在深色主题下出现白底白字。
  **唯一例外**是三个分区的「＋ 图片 / ＋ 音频 / ＋ 视频」按钮，见下。

**「＋」按钮按素材类型上色**（`--kind` 变量）：

```css
.pl-sec[data-kind=image] { --kind:#FF6600; }   /* 图片 · 橙 */
.pl-sec[data-kind=audio] { --kind:#0ABAB5; }   /* 音频 · 蒂芙尼蓝 */
.pl-sec[data-kind=video] { --kind:#7B61FF; }   /* 视频 · 紫（即梦 AI 星夜蓝紫） */
```

- 颜色只定义在 `.pl-sec` 上，按钮引用 `var(--kind)`。换色只改这三行，别去动按钮规则。
- **选择器必须写到 `.pl-sec .pl-add`（0,2,0）**：只写 `.pl-add`（0,1,0）会被
  `.pl-root button`（0,1,1）盖掉，按钮还是灰的；hover 同理要 `.pl-sec .pl-add:hover`（0,3,0）。
- 底色 / 描边用 `color-mix(in srgb, var(--kind) 22%, transparent)`，文字用
  `color-mix(in srgb, var(--kind) 74%, var(--fg-color,#d8d8d8))` —— 深色主题自动偏亮、
  浅色主题自动偏深，不用写两套。浏览器不认 `color-mix` 时前面那行 `color:var(--kind)` 兜底
  （未知函数属解析期无效，整条声明直接丢弃，不会出现「var() 替换失败 → 属性退回初始值」那种连锁坑）。

### 7.5 编号实现

`tags()` 与后端 `tag_map()` 是两份独立实现，规则必须一致：

参考模式：

- 图：`<Picture i>` / `@图i`
- 视频：`<Video i>` / `@视频i`
- 视频原声：`<Audio j>` / `@视频i原声`
- 独立音频：`<Audio j>` / `@音频j`

图生模式：

- `pick_keyframes()` 挑出来的两张给 `{ short: "@图1"/"@图2", role: "首帧"/"尾帧", noTag: true }`，**没有 tag**
- 没进首尾帧的图 `{ over: true, unset: true }`，缩略图变暗、不给 chip，但左上角角标还能点（用来改角色）
- 视频 / 音频 `{ unused: true }`，不给 chip

改动编号规则时，**要改三处**：`prompt_compile.py` 的 `tag_map()` + `pick_keyframes()`、
`pixlion_media_loader.js` 的 `tags()`、`pixlion_prompt.js` 的 `tags()`，并补一条 E2E 用例。

### 7.6 `@` 菜单

- 监听 textarea 的 `input/click/keyup`，匹配光标前 `@([^\s@]{0,12})$`。
- 候选来自 `mentionEntries()`，显示“短标签 + 真实标签”；图生模式下显示「（首帧，不产生标签）」。
- `ArrowUp/Down` 选择，`Enter/Tab` 插入，`Escape` 关闭。
- 插入时如果后面已经紧跟空白，不再补空格；另有 `collapseDoubleSpace()` 兜底。
- `onPromptKey` 里 `stopPropagation()`，避免触发画布快捷键。

### 7.7 上传与预览

- 上传：`api.fetchApi("/pixlion/media/upload", {method:"POST", body: FormData})`
- 预览：`api.apiURL("/view?filename=...&subfolder=pixlion_media&type=input")`
- 缩略图：`api.apiURL("/pixlion/media/thumb?file=...&kind=...&t=...")`
- 遇到 404/405 直接提示“请重启 ComfyUI”，因为路由没挂上。
- 拖拽上传按**落点分区**收：拖到音频区就只能放音频，放错格式给中文提示，不会静默塞进别的区。

### 7.8 提示词接外部文本节点 + 高度可拖

`prompt_text` 是 `force_input=True` 的纯 socket，所以前端**没有对应 widget**，
判断接线只能看 `node.inputs`：

```js
get promptInput() { return this.node.inputs?.find((i) => i.name === "prompt_text") || null; }
isPromptExternal() { return !!this.promptInput?.link; }
```

`syncPromptSource()` 按这个布尔值切三样东西：`textarea.readOnly`、
橙色标记 `.pl-ext` 的显隐、`.pl-tip` 的显隐（接线时藏掉，否则两段文字挤一行）。
触发点有两个：`build()` 末尾（首次渲染）和 `onConnectionsChange` 里 **只对
`type === 1 && name === "prompt_text"`** 的那次调用。只读时 `updateMention()` /
`insertMention()` 直接返回，避免 `@` 菜单在只读框里弹出来。

高度可拖**不用** textarea 自带的 `resize:vertical`，原因有两个：

1. 浏览器只在右下角留十几个像素的命中区，用户的原话是「只能通过右下角来调整」；
2. DOM 面板的高度被 `computeSize` 定死，拖大之后多出来的部分会被 `.pl-root` 的
   `overflow:hidden` 裁掉，看起来像「拖了没反应」。

现在的做法是 `.pl-prompt` 底下放一条 11px 高的 `.pl-grip`（`cursor:ns-resize`，
`dblclick` 复原），`pointerdown` 后监听 window 的 `pointermove` 改
`$ta.style.height`（56~520px），松手写进 `node.properties.pixlionPromptHeight`。

节点跟着变高的关键在 `syncHeight()`：**只算提示词区比默认状态多出来的那段**，

```js
promptExtra() { return Math.max(0, (this.$ta?.offsetHeight || PROMPT_H_MIN) - PROMPT_H_MIN); }
syncHeight() {
  const need = UI_HEIGHT + this.promptExtra();
  const delta = Math.round(need - this._uiHeight);   // _uiHeight 是上次的目标值
  if (Math.abs(delta) < 4) return;
  this._uiHeight = Math.round(need);
  node.setSize([node.size[0], node.size[1] + delta]);
}
```

用增量而不是绝对高度，是因为节点标题栏 + 插槽那部分高度不固定（接了 `vae`、
`audio_vae` 会有更多插槽），做差能把这段常量抵消掉，不用猜 `+46` 这种魔数。

另外两处必须同步，否则框架重排时会把面板压回 620：

```js
getMinHeight: () => this._pixlionUI?._uiHeight || UI_HEIGHT,
domWidget.computeSize = (width) => [width, (this._pixlionUI?._uiHeight || UI_HEIGHT) + 8];
```

> `PROMPT_H_MIN = 56` 必须和 CSS 里 `.pl-ta` 的 `min-height` 保持一致 ——
> `promptExtra()` 就是拿它当「没拖过的基准高度」用的。

### 7.9 提示词节点（`web/js/pixlion_prompt.js`）

独立文件、独立扩展名 `PixLion.Vbox.Prompt`，样式全部用 `.pp-` 前缀，不和素材库的 `.pl-` 打架。
两个文件都用 IIFE 外的顶层 `const`，**预览工具里必须各自包一层 `(function(){})()`**，
否则同名常量（`NODE_CLASS` / `MODE_IMAGE` …）会撞车报 SyntaxError。

#### 素材从哪来

提示词节点不持有一份素材清单，而是顺 `media` 输入的连线去读上游节点的 widget：

```js
// node.inputs[i].link 可能是数字（老前端）也可能是 LinkObject（新前端）
const info = typeof link === "object" ? link : (graph.links?.get?.(link) ?? graph.links?.[link]);
const upstream = graph.getNodeById(info.origin_id);
const raw = getWidget(upstream, "media_data")?.value;
const modeLabel = getWidget(upstream, "mode")?.value;
```

不调用后端是因为 `@` 菜单要在按键瞬间出候选，走一次 HTTP 往返太慢；素材清单在前端本来就有。

`refreshUpstream()` 的幂等判断用 **`media_data` 字符串引用比较**，
因为每次 `save()` 都是 `JSON.stringify` 出的新字符串。
触发点三个：`build()`、`onConnectionsChange`（只认 `type===1 && name==="media"`）、
`onDrawForeground`（素材库那边增删素材不会通知本节点，只能靠重绘时比对兜住）。

#### @ 菜单为什么挂在 body 上

```css
.pp-at { position: fixed; z-index: 9999; }
```

留在节点里会被节点边界裁掉（菜单在文本框下方，很容易超出面板），
所以第一次打开时 `document.body.appendChild(this.$at)`，
坐标按 `textarea.getBoundingClientRect()` 现算，下面放不下就翻到上方：

```js
menu.style.top = below + height > window.innerHeight - 8 && above > 8 ? above : below;
```

节点删除时 `onRemoved` 里 `detachMenu()` 把它收走，否则会留在页面上。

#### 缩略图

| 素材 | 地址 |
|---|---|
| 图片 | `/view?filename=…&subfolder=…&type=input` |
| 视频 | `/pixlion/media/thumb?file=…&kind=video&t=<start>`（后端抽帧） |
| 音频 | 不打图，渲染 🎵 |

`<img loading="lazy">`，缩略图 48×34、`object-fit: cover`。

#### 角标的对比度（v0.3.3）

首尾帧角标原来写在缩略图**底部通栏**、半透明深底 + 浅字、9.5px。用户反馈「太小看不清」，
但根因不是字号小，而是**底色和字色都在往背景靠**，放大字号也只是糊得更宽。

参照 MiniMaxH3Director 那套：**实心亮底 + 深色字**，色值直接取样 `#4AEC85`（首帧）/ `#DE942D`（尾帧），
文字 `#0c1a12` / `#20160a`，11px/600，左上角 `left/top:4px`、`padding:3px 7px`、`radius:5px`。
压实拍照片上也能分离出来，不依赖 `text-shadow` 补救。

三态不能都做成实心，否则「你指定的」和「自动挑的」就分不出来了：

| 状态 | 样式 | 为什么 |
|---|---|---|
| 已指定 | 实心满色 + 深字 | 最扎眼，这才是你要找的那张 |
| 自动挑的 | 只描边 + 深底 + 亮字 | 低一档，一眼看出不是自己选的 |
| 未参与 | 常态只有一个 `＋`，悬停由 CSS `.pl-img:hover .pl-role.none i` 展开「首/尾」 | 十几张图每张挂三个字会盖掉半张缩略图 |

`@图N` 同时从左上也挪到**左下**，让出角位，字号提到 11px 并改用 `Consolas` 优先的字体栈
（等宽变量字体在小字号下 `@` 的内圈会糊成一个实心点）。

#### 高度为什么要「量内容」而不是常量

素材库那边用「常量 UI_HEIGHT + 提示词多出来的增量」就够，因为分区是 flex 撑满、内部滚动。
提示词节点不行：`@图1 … @视频1原声` 的 chips 会随素材数量换 2~4 行，节点窄了换行更多，
写死高度二话不说就把底部「追加素材清单」那行裁掉（这个 bug 在预览里一眼能看到）。
所以改成 `contentHeight()` 直接累加各子块 `offsetHeight` + `row-gap` + 上下 padding：

```js
syncHeight() {
  const need = Math.max(UI_HEIGHT, this.contentHeight());
  …按 delta 改节点高度…
}
```

chips 变化时用 `queueHeightSync()`（一帧去抖）触发重算，避开正在进行的 canvas 绘制。

#### 编号表

`tags()` 是**第三份**同规则实现，和 `prompt_compile.tag_map()`、素材库的 `tags()` 必须一致。
改动编号规则要三处一起改，并重跑 `_local_test.py`
（它会断言提示词节点与素材库的编译结果逐字相同）。

#### 框内的引用胶囊（2026-12-10）

引用列表从框**外**搬到了框**内**顶部：`border` 从 `.pp-ta` 上移到 `.pp-wrap`，
`.pp-chips` 变成 `.pp-wrap` 的第一个子元素，`.pp-ta` 改成无边框透明底。

```
.pp-wrap（边框 / 圆角 / overflow:hidden / :focus-within 高亮）
├── .pp-chips      一行一个胶囊：[17px 缩略图] @图1 <Picture 1>
├── .pp-ta         原生 textarea（无边框、背景透明）
└── .pp-at         @ 菜单（实际会被 attachMenu() 挪到 body）
```

- 缩略图走 `chipThumb(item)`：图片 `/view`、视频 `/pixlion/media/thumb` 抽帧、音频 🎵。
- 文字色 **#3ee0d5**（青绿，对应调色板里的 `#0ABAB5` 系），和 `@` 菜单里的 `<b>`、
  顶部来源标记 `.pp-src em` 统一。
- **为什么不做「文字里带图」**：原生 `textarea` 没法给其中几个字上色/插图。镜像 overlay
  （透明 textarea + 背后渲染富文本）在插图后会改变文本宽度，光标和显示立刻错位；
  真要做只能换 contenteditable，IME / 选区 / 撤销全部要自己实现，代价太大。

### 7.10 面板跟随节点缩放（`syncPanel`）

旧实现是**反的**：`_uiHeight` 写死 `UI_HEIGHT`（500），节点高度按内容撑 ——
用户拖大节点时外框变大、DOM 面板还是 508 高，底下留一大块空白。

现在：

```js
syncPanel() {
  const minPanel = UI_HEIGHT + this.promptExtra();   // 内容最小高度 → 给 getMinHeight
  if (node.size[1] < chrome + minPanel) node.setSize([w, chrome + minPanel]);  // 拖小了撑回来
  const room = Math.max(UI_HEIGHT, node.size[1] - chrome - 8);                 // 实际高度 → 给 computeSize
  if (room !== this._uiHeight) { this._uiHeight = room; root.style.height = room + "px"; }
}
```

三个要点：

- **`_minPanel` 和 `_uiHeight` 必须分开**。`getMinHeight` 返回 `_minPanel`；
  如果返回 `_uiHeight`（跟着节点走），节点高度永远等于「当前高度」，就再也拖不小了。
- `onResize` 里调一次 `syncPanel()`（`originalResize` 要照常调用，litegraph 自己的 arrange 在里面）。
- `root.style.height` 是兜底：框架这一帧没重排 DOM widget 时先自己铺满；
  值和 `computeSize` 用的是同一个 `_uiHeight`，谁生效都一样。

内容自适应靠 CSS：`.pl-sec { flex:1 0 auto }` 让分区均分多余高度，
图片区 `grid auto-fill` 让卡片跟着宽度变 —— JS 只管高度，别在 resize 里手算列数。

### 7.11 首尾帧角色（`items[].role`）

图生模式原来「只取前两张」，现在可以指定哪两张：

| 层 | 位置 | 规则 |
|---|---|---|
| 数据 | `media_data.items[i].role` | `""` / `"first"` / `"last"`，存英文 key，中文「首帧/尾帧」只用于显示 |
| 后端 | `prompt_compile.pick_keyframes()` | 先找 role，都没有才回落前两张 |
| 前端 ×2 | 素材库 `pickKeyframes()`、提示词节点 `pickKeyframes()` | 必须与后端逐字同规则 |

- **首帧、尾帧各只允许一个**。前端 `cycleRole()` 设某个之前会清掉同类；
  后端取列表里第一个（防御旧数据/手改 JSON 造成重复）。
- **只设尾帧合法**：`first_frame` 传 `None`，摘要显示「仅尾帧」。
- `cycleRole()` 在用户第一次点角标时，会先把「自动挑的两张」落成显式 role
  （`materialize`）。否则一改某张，另一张的自动角色就跟着失效，看着像凭空丢了尾帧。
- 角标三态：实心蓝「首帧」/ 实心橙「尾帧」= 手工指定；虚线空心 = 自动；`＋ 首/尾` = 不参与。

---

## 8. 开发环境与安装

### 8.1 目录联接（当前方式）

```powershell
New-Item -ItemType Junction `
  -Path  "D:\AI\ComfyUI-Pro2.3\ComfyUI\custom_nodes\PixLion-Vault" `
  -Target "H:\workbuddy\GitHub\PixLion-Vault"
```

改源码不用复制；删除联接用（`rmdir` 只删联接本身）：

```cmd
rmdir "D:\AI\ComfyUI-Pro2.3\ComfyUI\custom_nodes\PixLion-Vault"
```

> **绝对不要**对联接用 `rmdir /s` 或 `Remove-Item -Recurse`：老版本 PowerShell 有连目标内容一起删的风险。
> 执行前确认路径别写错。

### 8.2 生效方式

| 改动 | 生效方式 |
|---|---|
| Python（`nodes.py` / `media_io.py` / `prompt_compile.py` / `__init__.py`） | **重启 ComfyUI** |
| 前端 JS / CSS | 浏览器 `Ctrl+F5` |
| 新增/修改 HTTP 路由 | **必须重启**（aiohttp 路由只在启动时挂） |
| 工作流 JSON | 重新打开工作流或刷新页面 |

### 8.3 启动

```bash
D:\AI\ComfyUI-Pro2.3\run_nvidia_GPU启动.bat
```

或双击 `D:\AI\ComfyUI-Pro2.3\ComfyUI Pro启动器-v1.0.3.exe`。

### 8.4 当前项目没有 Git 仓库

`H:\workbuddy\GitHub\PixLion-Vault` 目前不是 `git` 仓库，改动靠 `dev/snapshot.py` 存档。要纳入版本管理可以自行 `git init`，但注意别把 `dist/`、`.workbuddy/archive/`、`__pycache__` 一起提交。

---

## 9. 测试与验证

### 9.1 环境自检

```bash
D:/AI/ComfyUI-Pro2.3/python/python.exe -c "import torch, av; print('torch', torch.__version__, 'av', av.__version__)"
```

### 9.2 按安装路径 import

```bash
D:/AI/ComfyUI-Pro2.3/python/python.exe -c "
import sys, importlib.util
sys.path.insert(0, r'D:/AI/ComfyUI-Pro2.3/ComfyUI')
p = r'D:/AI/ComfyUI-Pro2.3/ComfyUI/custom_nodes/PixLion-Vault/__init__.py'
spec = importlib.util.spec_from_file_location('pixlion_installed', p, submodule_search_locations=[p.rsplit('/',1)[0]])
m = importlib.util.module_from_spec(spec); sys.modules['pixlion_installed'] = m
spec.loader.exec_module(m)
print(list(m.NODE_CLASS_MAPPINGS), list(m.NODE_DISPLAY_NAME_MAPPINGS.values()))
"
```

预期：`['PixLionMediaBox', 'PixLionMediaRefToVideo']` + 两个中文显示名。

### 9.3 后端双节点链路

```bash
D:/AI/ComfyUI-Pro2.3/python/python.exe H:/workbuddy/GitHub/PixLion-Vault/dev/_local_test.py
```

覆盖：素材生成、`PixLionMediaBox.execute`、素材库 dict、生成条件分派、解码裁剪、音频切片、
`@` 编译、`ref_*` 形状、`keyframes` 形状、两种模式的互斥拦截、旧包兼容、上限校验、非法 `@`、
未接素材库的中文报错。

用假的内置节点（`FakeRef` / `FakeI2V`）截获调用参数，因此能直接断言：
走到哪个分支、`first_frame` / `last_frame` 有没有值、`prompt` 里是否还带 `<Picture>` 标签。

> 脚本会自动探测 `D:/AI/ComfyUI-Pro2.3` / `Pro2026` / `Pro`，并用第一个存在的 ComfyUI。
> 2026-12-10 在 Pro2.3 上复跑通过：4s 视频裁 1–3s 得 49 帧、音频裁 0.5–2s 得 48000 采样、
> `@` 编号与 `ref_*` 形状正确、图生模式 `@图1 的女孩走向 @图2 的门` 编译成
> `首帧的女孩走向 尾帧的门`、三条模式拦截错误均为中文。

### 9.4 安装包自检

```bash
python dev/package.py
D:/AI/ComfyUI-Pro2.3/python/python.exe dev/_verify_package.py dist/PixLion-Vault_v0.3.1_20261210.zip
```

65 项检查：zip 顶层目录、必需文件、真实环境 import、**三个节点**/输入输出、
`mode` 选项文案、`force_input` 的两处纯 socket（素材库 `prompt_text`、生成条件 `prompt`）
与「widget 顺序仍以 mode 打头」、提示词节点的 `media` 可选、`media` 可选、3 条路由、
WEB_DIRECTORY、两个 JS 的关键字（含模式常量、分区顺序、缩略图、`position:fixed`、
`syncLegacyPrompt`）、`cycleRole` / `syncPanel` / 框内胶囊缩略图、包内文件与源码 sha256 一致。

### 9.5 前端面板可视验证（改 UI 后必跑）

```bash
D:/AI/ComfyUI-Pro2.3/python/python.exe dev/_ui_preview.py
# 产出 dev/_ui_preview.html：把两个真实 JS 内联进假 ComfyUI 环境，渲染三列
```

它 mock 了 `window.comfyAPI`（`apiURL` 返回内联 SVG 当缩略图）和假节点对象，
走的是真的 `registerExtension` → `onNodeCreated` → `MediaLoaderUI` / `PromptUI` 路径，
所以布局问题、样式冲突、@ 菜单缩略图都能一眼看到，不用起 ComfyUI。

> 两个 JS 都用顶层 `const`，同一个 module 里内联会撞名，所以各自包一层
> `(function(){ … })();`。这是这个预览工具特有的处理，不要照搬进插件。

截图技巧：**用 `--force-device-scale-factor=1`**。scale=2 时无头 Edge 会出现
小字号粗体「上半截消失」的合成伪影，看起来像 CSS 裁切，其实是渲染 bug，别被它带偏。

**还要加 `--virtual-time-budget=2000`**。预览页的自检是 `async` + `await sleep(260)` 才把
提示词节点挂上去、再打开 @ 菜单的，直接 `--screenshot` 会在计时器跑完前就抓图 ——
表现为「第三列节点是空的 / @ 菜单没打开」，看起来像代码坏了，其实只是抓到早了。
窗口宽度也要给够（三列固定 500 + 500 + 470 + 间距 ≈ 1520），否则只截到前两列：

```bash
msedge --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
       --virtual-time-budget=2000 --window-size=1540,680 \
       --screenshot=dev/_ui_preview.png "file:///<绝对路径>/dev/_ui_preview.html"
```

三列分别是：素材库（参考生视频）/ 素材库（图生 / 首尾帧）/ 提示词节点（**@ 菜单打开着**）。
末尾的自检会把结果写进 `document.title`，用 `--dump-dom | grep SELFCHECK` 读：

```
SELFCHECK {"menuItems":7,"menuThumbs":6,"firstTag":"@图1","promptGrew":100,
           "promptBack":true,"boxPromptHidden":true,"boxNote":"提示词用「🦁 提示词」节点写"}
```

`menuItems=7` = 4 图 + 1 视频 + 1 视频原声 + 1 音频；`menuThumbs=6` 是因为音频不打图（用 🎵）。

### 9.6 前端 jsdom 冒烟 / 真浏览器 E2E

历史验证用过的脚本在 `C:/Users/admin/AppData/Local/Temp/pljs/`，**该临时目录当前已不存在**，换机器也会丢。需要复现时按 README 第 6 节的 E2E 步骤重建：

1. 起 CPU 实例：`D:/AI/ComfyUI-Pro2.3/python/python.exe -s main.py --cpu --port 8299 --disable-auto-launch --preview-method none`
2. 用无头 Edge + playwright-core 打开工作流副本
3. 上传三件素材、裁剪 0.5–2.5s、插入 `@`、检查 `media_data`
4. 注意用 `app.graph.configure(data)`，不要用 `app.loadGraphData`（Vue store 会 `structuredClone` 报错）

### 9.7 真实采样

仓库内没有自动化的真实采样测试。需要在 GPU 实例上加载 H3 CLIP + 双 VAE，手动跑一次完整工作流；CPU 上太慢，不作为 CI 项。

图生模式要额外确认一件事：`vae` 一定要连上，否则会在执行时报
「图生 / 首尾帧模式必须给 vae」，这是刻意不降级的。

---

## 10. 打包、交接、快照

### 10.1 安装包

```bash
python dev/package.py                 # 自动读 pyproject 版本号
python dev/package.py 0.2.1           # 手动指定版本
```

产物：`../PixLion-Packages/PixLion-Vault_v<版本>.zip`（目录只留最新版，打包时旧版自动归档到 `../PixLion_Backup_20261215/old_packages/`）

- 只含 8 个运行时文件
- zip 内顶层固定 `PixLion-Vault/`
- 打包前先做 Python 语法 `compile()` 自检
- 同时生成 `../PixLion-Packages/PixLion-Vault交接包_v<版本>.zip`（插件 + `接管记录.md`；工作流副本存在时才带）

### 10.2 开发快照

```bash
python dev/snapshot.py [标签]
```

产物：`.workbuddy/archive/PixLion-Vault_<日期_时间>[_标签].zip`

含源码、`web/`、`dev/`、`README.md`、`DEVELOPMENT.md`、`MEMORY.md`、工作流副本（存在时）、`MANIFEST.txt`（每文件 sha256）。

### 10.3 区别

| 包 | 给谁 | 内容 |
|---|---|---|
| `package.py` | 使用者 | 只要运行时文件，解压进 `custom_nodes` 就能跑 |
| `CHANGELOG.md` | 发布物 | 版本记录 + 编号规则（打一次包 +1，编号空间 v0.0.1~v9.9.99，满位往左进） |
| `snapshot.py` | 开发者 | 含 dev 脚本、截图、工作流、记忆、MANIFEST |

### 10.4 当前产物

- `../PixLion-Packages/PixLion-Vault_v0.3.11.zip`
- `../PixLion-Packages/PixLion-Vault交接包_v0.3.11.zip`
- `../PixLion-Packages/接管记录.md`

---

## 11. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 节点列表里没有 PixLion | 目录没放对 / 没重启 / import 失败 | 看 ComfyUI 启动日志；确认 `custom_nodes/PixLion-Vault/__init__.py` 存在 |
| 上传返回 405 / 404 | 路由没挂上（热重载不补挂） | 完全重启 ComfyUI |
| 上传返回 400 “不支持的素材格式” | 后缀不在白名单 | 转成支持的后缀 |
| 上传返回 400 “单个视频不能超过 800MB” | 超过上限 | 压缩 / 裁剪后上传 |
| 执行时报“素材已不存在” | `input/pixlion_media/` 里的文件被删/改名 | 重新上传 |
| 执行时报“素材路径越界” | `media_data` 里写了 `../` 或绝对路径 | 只允许 `input/` 下的相对路径 |
| 提示词报“引用了不存在的素材” | `@图5` 但只有 2 张图 | 删除引用或补素材 |
| 视频报“不足 5 帧” | 裁剪区间太短 | 至少保留约 0.25s |
| 视频被截断 | 超过 15s 上限 | 缩短区间；前端会给红字提示 |
| 生成条件报“没有接素材库” | `media` 没连 | 把素材库的 `素材库` 接到 `media` |
| 生成条件报“需要 v0.44+” | ComfyUI 太旧 | 升级到带内置 H3 节点的版本 |
| 面板显示但保存后丢失 | 原生 widget 被误删/改名 | 保证 `prompt` / `media_data` 仍存在且被隐藏，不要改成 `serialize:false` 的 DOM 数据 |
| 深色主题下白底白字 | CSS 写死浅色 | 用 `rgba(128,128,128,.14)` 一类中性色 |

### 11.1 快速定位

```bash
# 节点是否注册
curl http://127.0.0.1:8188/object_info/PixLionMediaBox
curl http://127.0.0.1:8188/object_info/PixLionMediaRefToVideo

# 上传路由是否存在（405 说明没挂）
curl -i -X POST http://127.0.0.1:8188/pixlion/media/upload
```

浏览器端：F12 -> Network 看 `/pixlion/media/upload` 的响应体；Console 看扩展注册错误。

---

## 12. 扩展指南

### 12.1 新增一种素材类型

1. `media_io.py`：加 `KIND_EXTENSIONS`、`MAX_UPLOAD_MB`、`probe_media` 分支、`load_*`。
2. `nodes.py`：加 `MAX_*`、`parse_media_data` 的 kind 白名单、`build_references` 分支、`refs` 字典。
3. `prompt_compile.py`：加标签与 `@` 正则、`tag_map` 计数。
4. 前端：`KIND_EXTS`、`KIND_LABEL`、`tags()`、`card()`、裁剪面板。
5. 补 `_local_test.py` 与安装包校验。

### 12.2 换到别的模型（Wan / LTX 等）

- 复制 `PixLionMediaRefToVideo` 为新类，换掉 `MiniMaxH3ReferenceToVideo.execute`。
- 换 `prompt_compile.py` 的标签规则（不同模型对 `<Picture>` 的约定可能不同）。
- 上传、裁剪、面板、素材 dict 可以原样复用。

### 12.3 按素材设置 `video_max_edge`

当前是全局输入。要做成每条素材独立：

1. `media_data.items[]` 加 `videoMaxEdge`。
2. `parse_media_data` 保留该字段。
3. `build_references` 用 `item.get("videoMaxEdge") or global`。
4. 前端卡片加输入框，写回 item。

### 12.4 音频波形

后端加一条 `/pixlion/media/waveform`，返回按桶取峰的数组（如 300 个 `0..1` 值）；前端用 canvas 画。不要把整段 PCM 传给前端。

顺带可优化 `load_audio`：先按时间范围 seek，再解码，避免长音频全解。

### 12.5 把生成条件拆成独立插件包

如果确实要一个独立 `ComfyUI-PixLion-Vbox`：

1. 新包只保留 `PixLionMediaRefToVideo`。
2. 两个包都声明完全相同的自定义类型字符串：`io.Custom("PIXLION_MEDIA")`。
3. 素材库包保留 `PixLionMediaBox` 与素材 dict 结构（含 `mode` / `keyframes`）。
4. 两个包都装进 `custom_nodes`，连线类型才能匹配。
5. 注意节点类名/显示名不要重复注册。

---

## 13. 版本与变更

| 版本 | 日期 | 变更 |
|---|---|---|
| `0.2.0` | 2026-11-16 | 拆成双节点：媒体框 + H3 参考条件；双节点 E2E 通过 |
| `0.2.0` | 2026-12-10 | 路径改为 `H:\workbuddy\GitHub\ComfyUI-Pixlion`；安装到 Pro2.3；补开发文档；dev 脚本路径多探测 |
| `0.3.0` | 2026-12-10 | **加模式**：`image`（图生/首尾帧，走 `MiniMaxH3ImageToVideo`）/ `reference`（参考生视频，走 `MiniMaxH3ReferenceToVideo`）；节点改名「素材库」「Vbox 生成条件」、输出改名「素材库」；面板拆三分区（图片/音频/视频）并支持模式切换置灰；素材 dict 升到 `version 2`（加 `mode` / `mode_label` / `roles` / `keyframes`），旧包自动回落 `reference` |
| `0.3.0` | 2026-12-10 | 加 `prompt_text` 纯 socket（`force_input=True`），提示词可以接外部文本节点，接线时框变只读；素材包加 `prompt_source`（`local`/`external`）；提示词框改成整条底边可拖 + 节点跟着长高（修「只能拖右下角、拖了看不见效果」） |
| `0.3.0` | 2026-12-10 | **提示词拆成独立节点** `PixLionPrompt`（吃 `media`、出 `STRING`，@ 菜单带缩略图）；素材库面板移除提示词区（旧工作流的 `prompt` 非空时仍显示）；生成条件加 `force_input` 的 `prompt` 输入；素材包升到 `version 3`（`items[]` 带 `id`/`keepAudio`/`hasAudio`）；素材库 `UI_HEIGHT` 620→500；顺手修了 `[hidden]` 被 `display:flex` 盖掉的 bug |

版本号在 `pyproject.toml` 的 `[project].version`。改版本后重新打包，安装包文件名会自动带日期。

---

## 14. 相关文档

- `README.md`：使用说明、工作流替换步骤、已知限制
- `dist/接管记录.md`：换电脑接手清单
- `.workbuddy/memory/MEMORY.md`：项目长期记忆（铁律、坑、产物、待办）
- `.workbuddy/memory/2026-11-16.md`：双节点拆分与 E2E 全过程
- `.workbuddy/memory/2026-12-10.md`：路径迁移、安装、打包记录
