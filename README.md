# 🦁 PixLion Vault

> 对外品牌名 **PixLion Vault**（安装目录 / Python 包名仍为 `PixLion-Vault`，已并入 Vbox 主链 + llama 共 20 个，共 27 个节点）。

PixLion Vault 的自定义节点，把「素材管理」「提示词」「条件计算」拆开：

| 节点 | 干什么 | 输出 |
|---|---|---|
| `🦁 素材库（上传 / 裁剪）` | 图片 / 音频 / 视频三分区上传 → 卡片里裁剪时长；顶部切模式 | `素材库`（`PIXLION_MEDIA` 自定义类型） |
| `🦁 提示词（@素材）` | 大号提示词框，`@` 引用素材，**菜单里带缩略图** | `提示词`（STRING，编译成 `<Picture i>` 等） |
| `🦁 Vbox 生成条件（吃素材库）` | 吃 `素材库` + `提示词`，按模式调用内置 `MiniMaxH3ImageToVideo` 或 `MiniMaxH3ReferenceToVideo` | `正向条件` + `音视频潜空间` + `编译提示词` |

连线是三条（litegraph 不允许成环，所以提示词是「吃素材库、喂生成条件」）：

```
🦁 素材库 ─┬──────────────────────────→ media  ┐
           │                                   ├→ 🦁 Vbox 生成条件 → 正向条件 / 潜空间
           └→ media  🦁 提示词 → 提示词 (STRING) ┘
```

**两种模式**，覆盖了原本要摆四五个按钮才说得清的用法：

| 模式 | 走哪个内置节点 | 素材怎么用 | 对应你熟悉的说法 |
|---|---|---|---|
| `图生 / 首尾帧` | `MiniMaxH3ImageToVideo` | 只用图片：0 张 = 纯文生，1 张 = 首帧，2 张 = 首尾帧 | 文生视频 / 图生视频 / 首尾帧 |
| `参考生视频` | `MiniMaxH3ReferenceToVideo` | 图 / 视频 / 音频全部带编号参与 | 参考生视频 / 数字人 |

之所以不把「文生、图生、首尾帧、参考生、数字人」摊成五个按钮：那五种是**素材组合**的差异，
不是不同的代码路径。`图生/首尾帧` 模式下 0 图就是文生、1 图就是图生、2 图就是首尾帧；
`参考生视频` 模式下放 1 图 + 1 音频就是数字人。摆五个按钮会有三个落到完全一样的参数组合上。

切换模式**不删素材**，只把不参与的分区置灰（图生模式下音频/视频灰掉），切回来立刻恢复。

三个「＋ 图片 / ＋ 音频 / ＋ 视频」按钮按类型上色，扫一眼就知道点哪个区：
**图片橙 `#FF6600` / 音频蒂芙尼蓝 `#0ABAB5` / 视频紫 `#7B61FF`**。
颜色只定义在分区的 `--kind` 变量上，想换色改三行就行（见 `DEVELOPMENT.md` 7.4）。

拆开的好处：**素材库和提示词都可以单独摆在画布任意位置、一个工作流里放多套互不干扰**，
条件节点该贴哪儿还贴哪儿（原位替换 136）。

> 二次开发 / 排障 / 接口契约看仓库根目录的 `DEVELOPMENT.md`（不随安装包发布）；这份 README 偏使用说明。

它替代你工作流 `高质量minimaxH3官流单采+4k高清直出.json` 里这一整片：

| 原节点 | 作用 | 现在 |
|---|---|---|
| 137 / 139 / 167 / 171 / 172 / 173 `LoadImage` ×7 | 参考图 | 素材库·图片区（最多 9 张；图生模式只认首帧 + 尾帧） |
| 174 / 193 / 194 `LoadAudio` ×3 | 参考音频 | 素材库·音频区（最多 3 段） |
| 138 `PrimitiveStringMultiline` | 提示词 | `🦁 提示词` 节点（`@` 菜单带缩略图），接素材库的 `素材库` 输出 |
| 136 `MiniMaxH3ReferenceToVideo` | 条件计算 | `🦁 Vbox 生成条件` 节点，两种模式都在内 |

---

## 1. 目录结构

```
PixLion-Vault/
├── __init__.py          注册三个节点 + WEB_DIRECTORY
├── nodes.py             V3 节点定义：三个 schema、素材校验、解码调度
├── media_io.py          上传路由 / 素材探测 / 带裁剪的解码 / 缩略图
├── prompt_compile.py    @素材 → <Picture i> / <Video k> / <Audio j>（两种模式各一套规则）
├── web/js/pixlion_media_loader.js   素材库面板：三分区、模式切换、双滑块裁剪
├── web/js/pixlion_prompt.js         提示词面板：大文本框、@ 菜单（带缩略图）
├── CHANGELOG.md         版本记录 + 编号规则（随包发布）
└── dev/
    ├── _local_test.py           无前端时的后端联调脚本（三节点 + 两种模式）
    ├── _verify_package.py       验证安装包「解压即可用」（结构/import/schema/路由/字节一致）
    ├── _ui_preview.py           把真实前端 JS 塞进假环境，离线看面板长什么样
    ├── make_workflow_variant.py 生成工作流副本（幂等 + 图结构校验）
    ├── make_e2e_media.py        生成 E2E 用的图 / 带原声视频 / 音频
    ├── package.py               打安装包到 ../PixLion-Packages/（只含运行时文件，只留最新版）
    └── snapshot.py              打快照 zip 到 .workbuddy/archive/（含 dev/截图/工作流）
```

### 打包 / 存档

```bash
python dev/package.py                  # 安装包 → ../PixLion-Packages/PixLion-Vault_v<版本>.zip（旧版自动归档）
python dev/_verify_package.py ../PixLion-Packages/xxx.zip   # 验证安装包能独立 import、节点/路由/前端齐全
python dev/snapshot.py [标签]           # 开发快照 → .workbuddy/archive/
```

区别：**package 是给别人装的**（解压进 `custom_nodes` 就能跑），
**snapshot 是给自己回滚的**（多带 dev 脚本、截图、工作流副本和 MANIFEST/sha256）。

---

## 2. 六个关键实现点

### ① 数据和界面分离：DOM 面板外面套一层「隐形 widget」

ComfyUI 的自定义 UI 最容易踩的坑是「界面画出来了，但存档丢了」。
这里的做法是：**所有数据都放在原生 widget 里**，DOM 面板只是它们的外壳。

```python
io.Combo.Input("mode", options=["图生 / 首尾帧", "参考生视频"]),   # 模式（排第一，别插队）
io.String.Input("prompt", multiline=True, default=""),           # 提示词正文
io.String.Input("media_data", multiline=True, default="[]")      # 素材清单 JSON
```

```js
// 把原生 widget 藏起来（占 0 高度），值照常参与序列化
widget.computeSize = () => [0, -4];
widget.hidden = true;
```

于是：保存 / 读取 / 复制粘贴 / 撤销重做 / 导出 API，全部由 ComfyUI 自己处理，
我们不需要碰 `onSerialize`，也不需要自己发明存档格式。

> `mode` 必须排在 schema 第一项。`widgets_values` 是按顺序存的，
> 把新 widget 插在中间会让旧工作流的值整体错位。前端虽然把它隐藏了，也仍然按名字取值。

素材清单长这样（前端写入、后端读取）：

```json
{"version":1,"items":[
  {"id":"m_1","kind":"image","file":"pixlion_media/xxx.png","name":"a.png"},
  {"id":"m_2","kind":"video","file":"pixlion_media/yyy.mp4","name":"b.mp4",
   "duration":4.02,"start":1.5,"end":3.5,"hasAudio":true,"keepAudio":true}
]}
```

注意**模式不存在这里**，它是独立的 `mode` widget。素材清单只记「有哪些素材、裁了哪一段」，
这样切模式时素材原样保留、不用改 `media_data`。

### ② 上传：自己开 aiohttp 路由，落到 `input/pixlion_media/`

ComfyUI 自带的 `/upload/image` 只认图片，视频/音频要么被改名要么被拒。
所以直接挂一条自己的路由（`PromptServer.instance.routes`）：

```python
def register_routes(server=None) -> bool:
    server = server or getattr(PromptServer, "instance", None)
    if server is None:
        return False                       # 单测 / 静态扫描时静默跳过
    routes = server.routes
    routes.post("/pixlion/media/upload")(pixlion_upload)
    routes.get("/pixlion/media/thumb")(pixlion_thumb)
    routes.get("/pixlion/media/probe")(pixlion_probe)
    return True
```

落盘位置刻意选在 `input/` 下，好处是：

* 预览直接用内置 `/view?filename=..&subfolder=pixlion_media&type=input`，不用另写静态服务；
* 素材就是 ComfyUI 的普通输入文件，用户能自己管理、清理；
* 前端只记相对路径，工程换机器只要把 `input/pixlion_media` 一起带走。

安全上做了两层：文件名重写（时间戳 + 随机 + 白名单字符），
以及读文件时 `os.path.commonpath` 校验，禁止 `../` 越界读。

### ③ 裁剪：在解码阶段切，不生成中间文件

没有调 ffmpeg，全部用 PyAV：

```python
container.seek(int(start * av.time_base), backward=True)   # 先跳到起点，长视频不用全解
...
if stop is not None and frame_time > stop: break           # 到终点就停
```

视频还要**重采样到 24fps**（MiniMax H3 的时间基准），做法是为每个目标时刻挑最近的一帧：

```python
while target <= times[-1]:
    while cursor + 1 < len(times) and abs(times[cursor+1]-target) <= abs(times[cursor]-target):
        cursor += 1
    frames.append(samples[cursor][1])
    target += 1.0 / 24
```

音频则是解完统一切样本：`wave[:, int(start*sr):int(end*sr)]`。

顺带两个保护：解码分辨率上限 `video_max_edge`（默认 1280，防止 1080p×15s 吃掉几个 G 内存）；
帧数不足 5 帧直接报中文错（内置节点要求 ≥5 帧）。

### ④ @素材 → `<Picture i>` / `<Video k>` / `<Audio j>`

内置 tokenizer（`comfy/text_encoders/minimax.py`）按**呈现顺序**给素材打标签：

```python
# 先所有参考图 → 再逐个参考视频（原声的 <Audio j> 排在该 <Video k> 之前）→ 最后独立音频
add_text("<Picture %d>: " % counters["image"])   # 三类各自从 1 开始计数
```

所以 `@图1` 必须编译成 `<Picture 1>`，而不是随便贴个文件名。`prompt_compile.py` 就是干这个：

```
参考 @图1 的女孩在 @图2 的房间里走动，动作参考 @视频1，音色用 @音频2，环境声用 @视频1原声
        ↓
参考 <Picture 1> 的女孩在 <Picture 2> 的房间里走动，动作参考 <Video 1>，音色用 <Audio 2>，环境声用 <Audio 1>
```

**这里是最容易错的地方**：视频带原声时，它的 `<Audio>` 序号会**先占位**，
所以后面的独立音频序号要往后顺延。3 个素材的顺序是「图1、视频1(带原声)、音频1」时，
音频 1 实际是 `<Audio 2>`。前端 chip 和 `@` 菜单都会把真实编号显示出来，避免用户数错。

引用了不存在的素材（比如只有 2 张图却写 `@图5`）会直接抛中文错误，而不是悄悄透传给模型。

**图生 / 首尾帧模式是另一套规则**：图片是通过 `first_frame` / `last_frame` 传进模型的，
不产生任何 `<Picture>` 标签。所以这个模式下 `@图1` 会被换成「首帧」、`@图2` 换成「尾帧」：

```
@图1 的女孩转身看向 @图2 的门
        ↓
首帧的女孩转身看向 尾帧的门
```

不直接删掉 `@图1`，是因为删掉后句子会断成「 的女孩转身」；换成词既读得通，
也和缩略图上的角标用词一致。这个模式下写 `@视频` / `@音频` 会直接报错 —— 它们根本没解码，
静默变空引用只会得到一张莫名其妙的图。

### ⑤ 调内置节点：**必须用关键字传参**

内置签名是 `execute(cls, clip, prompt, width, height, length, ref_image_size="match", vae=None, audio_vae=None, ...)`。
注意 `prompt` 排在第 2 位，`vae / audio_vae` 在后面——按位置传会整体串位。所以这里全用关键字：

```python
result = MiniMaxH3ReferenceToVideo.execute(
    clip=clip, prompt=compiled, width=int(width), height=int(height), length=int(length),
    ref_image_size=ref_image_size, vae=vae, audio_vae=audio_vae,
    ref_images=..., ref_videos=..., ref_video_audios=..., ref_audios=...,
)
```

图生模式走的是另一个节点，签名也不一样 —— 这个 `vae` 是**必填**（不是可选），
因为首帧尾帧要先 `vae.encode()` 成 latent 才能塞进 `minimax_keyframes`：

```python
result = MiniMaxH3ImageToVideo.execute(
    clip=clip, vae=vae, prompt=compiled, width=int(width), height=int(height), length=int(length),
    first_frame=keyframes.get("first_frame"),   # None 就是不要
    last_frame=keyframes.get("last_frame"),
)
```

没接 `vae` 时给的是「图生 / 首尾帧模式必须给 vae……不想接就把模式改成参考生视频」，
**不会静默降级成文生**——那样用户会以为首帧生效了。

这样做还有个好处：**行为永远跟官方 ref2v 一致**（VAE 编码、视频裁剪对齐 17k+5、文本编码顺序全都不重复实现），
以后官方改逻辑也自动跟上。唯一的代价是必须 v0.44+，没有内置节点时会给出明确提示而不是崩栈。

### ⑥ 节点之间用自定义类型传「素材库」

ComfyUI 没给「任意 JSON 数据」的通路，但允许插件自己声明类型（Impact Pack 的 `PIPE` 就是这么干的）：

```python
MediaPack = io.Custom("PIXLION_MEDIA")
```

素材库输出一个普通 dict（Python 侧就是对象，不序列化），提示词节点和条件节点声明同名输入即可接上：

```python
pack = {"version": 3, "mode": "reference", "mode_label": "参考生视频",
        "prompt": 编译后提示词, "prompt_source": "local" | "external",
        "legend": 素材清单, "counters": {...}, "roles": {...},
        "items": [...],       # 带 id / keepAudio / hasAudio，提示词节点靠它复现编号表
        "refs": {...},        # reference 模式：四组参考张量
        "keyframes": {...}}   # image 模式：first_frame / last_frame
```

两种模式各填一个字段，另一个是空 dict —— 这样同一个类型能在两条路径上流转，
不用为图生模式再造一个 `PIXLION_MEDIA_I2V`。

三个注意点：

* **`items` 里必须有 `id` / `keepAudio` / `hasAudio`**：提示词节点是独立进程节点，
  拿不到素材张量，只能靠这三样从 `items` 复原出和素材库完全一致的编号表
  （否则视频原声的 `<Audio j>` 序号会错位）。
* **提示词有两条路**：`🦁 提示词` 节点编好接进生成条件的 `prompt` 就用它；
  没接就用素材库 `prompt` 参数里的那份（旧工作流）。
* **条件节点要能自己活着**：`media` 是 `optional` 输入，没接线时抛中文错
  「没有接素材库：请把「🦁 素材库」节点的 素材库 输出接到本节点的 media 输入。」，
  而不是抛一个 `AttributeError: 'NoneType'`。旧工作流里的包没有 `mode` 字段，
  `normalize_mode(None)` 会回落成 `reference`，所以老工作流打开行为不变。

分工也很清楚：**素材库只负责「有哪些素材、要不要 / 怎么裁剪、提示词写了什么、这次用哪种模式」，
解码、标签编号校验、调内置节点全在条件节点里**。所以素材库没有 clip/vae 依赖，
CPU 实例上也能单独跑通、单独预览。

---

## 3. 安装

插件名 **`PixLion-Vault`**
（插件标识、安装目录、源码目录三者同名，2026-12-10 统一）。

已用目录联接挂到本机整合包（2026-12-10，v0.3 改名后重建）：

```
D:\AI\ComfyUI-Pro2.3\ComfyUI\custom_nodes\PixLion-Vault
  → H:\workbuddy\GitHub\PixLion-Vault
```

> 从 v0.2 升级：旧目录 `ComfyUI-PixLion-MediaLoader` 必须删掉（或先删联接再建新名）。
> 两个目录指向同一份源码时，ComfyUI 会把节点注册两次、`/pixlion/media/*` 路由挂两次，
> 表现为节点重复或启动报错。删目录联接不会动到 H 盘的源码。

换到别的整合包时，用同样的方式建联接，改代码不用反复拷贝：

```powershell
New-Item -ItemType Junction `
  -Path  "<整合包>\ComfyUI\custom_nodes\PixLion-Vault" `
  -Target "H:\workbuddy\GitHub\PixLion-Vault"
```

要拷到别的整合包，直接 `robocopy` 整个目录即可（`dev/` 可以不带）。
改完 Python 要**重启 ComfyUI**；只改 JS 的话浏览器 `Ctrl+F5` 刷一下。

> ⚠️ 上传接口（`/pixlion/media/*`）是**在 ComfyUI 启动时**挂到 aiohttp 路由表上的，热重载不会补挂。
> 所以第一次装好、或者升级过 Python 代码之后，**必须重启一次**，否则上传会返回 `405 Method Not Allowed`
> （请求落到静态文件处理器上）。前端遇到 404/405 会直接提示「请重启 ComfyUI」。

依赖：**零新增**。`av / Pillow / numpy / torch` 都是 ComfyUI 自带环境里的。

---

## 4. 在工作流里怎么替换

打开 `高质量minimaxH3官流单采+4k高清直出.json`：

1. 删掉 `136`，以及 `137 / 139 / 167 / 171 / 172 / 173`（LoadImage）、`174 / 193 / 194`（LoadAudio）。
   `138`（`PrimitiveStringMultiline`）一起删掉，提示词改由 `🦁 提示词` 节点写。
2. 在原 `136` 的位置放 **`🦁 Vbox 生成条件（吃素材库）`**，接上原来 136 的四条线：

   | 目标 | 来源 |
   |---|---|
   | `clip` | 128 `CLIPLoader` |
   | `vae` | 119 `VAELoader`（video vae） |
   | `audio_vae` | 120 `VAELoader`（audio vae） |
   | `width` / `height` | 115 `ResolutionSelector` 的两个 INT 输出 |
   | `length` | 131 `ComfyMathExpression` 的帧数输出 |

3. 在画布任意空位放 **`🦁 素材库（上传 / 裁剪）`**，把它的 `素材库` 输出接到生成条件节点的 `media`。
4. 再放一个 **`🦁 提示词（@素材）`**，两根线：

   | 从 | 到 |
   |---|---|
   | `素材库.素材库` | `提示词.media`（它才知道 `@图1` 对应哪张图） |
   | `提示词.提示词` | `生成条件.prompt` |

5. 生成条件节点的输出（和原来 136 一样）：

   | 输出 | 接到 |
   |---|---|
   | `正向条件` | 126 `BasicGuider` 的 positive |
   | `音视频潜空间` | 125 `SamplerCustomAdvanced` 的 latent_image |
   | `编译提示词` | 可选，接文本预览 / 存日志 |

6. **在素材库顶部选模式**：

   * 默认 `参考生视频`，行为和原来的 136 完全一致，`vae` 接不接都能跑。
   * 切到 `图生 / 首尾帧` 时 **`vae` 必须接**（119 那条线本来就有，不用动）。
     这时音频/视频区会自动灰掉，只认**首帧 + 尾帧**两张图（默认取前两张，也可以自己指定，见 4.5）。

7. 在素材库里拖素材进对应分区（图片/音频/视频各一区），视频/音频点「✂ 裁剪」拖两个滑块定区间；
   到提示词节点里敲 `@` 选素材，菜单里能直接看到缩略图。

> 素材库的输出没接、或者接了但里面没素材时，生成条件节点会在执行时报中文错，不会静默出空结果。
> 从旧版本打开的工作流不用迁移：素材库里没有 `mode` 字段时一律按 `参考生视频` 处理。

### 4.1 为什么提示词要单独一个节点

原来提示词框塞在素材库面板底下，写长提示词的时候三块素材区被压得只剩一条缝，
来回滚动很难受；反过来说素材一多，提示词框又小得只能看见两行。

拆开之后：

* 提示词节点可以随便摆在画布上、随便拉大（`460 × 290` 起步，高度自己拖），
  和素材面板互不抢地方。
* 一个提示词可以**一稿多投**：同一个节点输出接到多个生成条件节点。
* 素材库面板回到纯粹管素材，矮了一截（620 → 500）。

**连线方向是固定的**：素材库 → 提示词 → 生成条件。不能反着接回素材库 ——
`素材库 → 提示词 → 素材库` 会成环，litegraph 会直接拒绝这根线。

### 4.2 `@` 菜单带缩略图

在提示词框里敲 `@`，弹出的候选里每一项左边都有预览图：

| 素材 | 预览 |
|---|---|
| 图片 | 原图缩略（`/view`，浏览器自己缩） |
| 视频 | 后端抽的第一帧（`/pixlion/media/thumb`），中间叠一个 ▶ |
| 音频 | 🎵 |
| 视频原声 | 同该视频的缩略图，标签是 `@视频1原声` |

右边跟你实际会插进文本的东西：短标签 `@图1` + 真实标签 `<Picture 1>` + 文件名。
`↑ ↓` 选、`Enter` / `Tab` 插入、`Esc` 关掉，规则和以前一样。

候选从**上游素材库节点的 `media_data` 实时读**（不是等后端返回），所以刚拖进去的素材，
切到提示词节点敲 `@` 立刻就能看到。没接素材库时菜单会直接提示怎么接。

菜单是挂在页面上的浮层，不受节点边界裁切；下面放不下会自动翻到上方。

### 4.3 提示词框高度

提示词框底下有一条**整条宽的横线把手**，按住上下拖就能改高度（双击复原，范围 140–720px）。
高度记在节点属性里，重新打开工作流还是这个高度；拖高时节点跟着一起长高，不会把框裁掉。

### 4.4 旧工作流的提示词去哪了

升级后打开旧工作流，素材库面板里的提示词框会**原样出现**（内容也照旧生效），
因为那段内容还在 `prompt` 参数里 —— 只是面板在你把它清空之前会一直保留这一块，
并在下方标一句橙色提醒，提醒你换成提示词节点写。

* 想继续用旧的：什么都不用动，它照旧编译。
* 想搬到新节点：把文字复制到 `🦁 提示词` 节点，然后把素材库里那段清空 —— 清空后那一块就自动收起来了。

素材库还留着一个 `prompt_text` 输入口（上一个版本加的「接外部文本节点」），
接 `PrimitiveStringMultiline` 这类节点仍然可用，接了就压过框里手写的内容。

### 4.5 首尾帧自己指定哪两张

`图生 / 首尾帧` 模式下，每张图片缩略图的**左上角有一个标签**，点它就能循环切换：

```
＋    →   首帧   →   尾帧   →   ＋（= 不参与）
```

* **实心绿 = 首帧，实心橙 = 尾帧**：你手工指定的，亮底深字，压在照片上也一眼能认出。
* **描边不填实**：你没指定，它按顺序自动挑的（第 1 张首帧、第 2 张尾帧）。
  第一次点任意一张时，这两张会自动「落实」成实心，免得另一张莫名其妙掉了。
* **只显示一个 `＋`**（悬停展开「首/尾」）且卡片发暗：这张不参与，点一下就能拉进来。
  常态压得很淡，是为了十几张图摆一起时不把缩略图盖成一片。

首帧、尾帧各只允许一张（设了新的，旧的自动让位）。只设尾帧不设首帧是合法的 ——
就是「不指定开头，只让结尾收束到这张图」，节点摘要会显示「仅尾帧」。

图片区头部会显示 `5 张 · 2 参与`，一眼看出有几张真正进了模型。

### 4.6 拖大节点，里面的内容会跟着变

拖节点右下角放大时，**面板会铺满整个节点**，里面的东西跟着重排：

* 图片缩略图变宽（按面板宽度自动排 4~6 列，不再是一堆 92px 小卡贴在左边）；
* 三个分区的边框一起长高，空分区的提示文字居中；
* 节点被拖小到装不下内容时，会自动卡在「标题栏 + 内容最小高度」，不会把内容裁掉。

> 上一版是反过来的（面板高度写死、节点跟着内容撑），所以拖大节点会出现「外框变大、面板不变、
> 底下空一块」的现象，这版修掉了。

### 4.7 提示词框里的引用胶囊

提示词框**内部顶部**会列出当前可用的引用，每个胶囊都带缩略图：
图片是真图、视频是抽出来的首帧、音频是 🎵。`@图1` 这类标签用青绿色，后面的 `<Picture 1>`
是它会被编译成的 H3 标签。点胶囊等同于在正文里插入引用。

> 文本框本身是原生 `textarea`，**没法给其中某几个字上色**。要让 `@图1` 直接变成"文字带图"的
> 富文本，得把 textarea 换成 contenteditable 编辑器 —— 输入法、选区、撤销都要重写，
> 风险远大于收益，所以引用信息用胶囊承载，正文保持纯文本。

---

## 5. 配套工作流副本

脚本仍可用，但**当前 Pro2.3 的 workflows 目录下没有原工作流**
`高质量minimaxH3官流单采+4k高清直出.json`，所以副本也尚未生成。
把原文件放回 `D:\AI\ComfyUI-Pro2.3\ComfyUI\user\default\workflows\` 后运行
`python dev/make_workflow_variant.py` 即可重新生成：

```
D:\AI\ComfyUI-Pro2.3\ComfyUI\user\default\workflows\
    高质量minimaxH3官流单采+4k高清直出【媒体加载器版】.json
```

原文件不会被改动。副本的改动（删 11 加 3，最终 39 节点 / 36 连线）：

| 动作 | 内容 |
|---|---|
| 删除 11 个节点 | `136` MiniMaxH3ReferenceToVideo、`138` PrimitiveStringMultiline、`137/139/167/171/172/173` LoadImage、`174/193/194` LoadAudio |
| 插入 `900` | `PixLionMediaRefToVideo`（生成条件，放在 136 原位，400×400，无面板所以不需要高） |
| 插入 `902` | `PixLionMediaBox`（素材库，470×780，`find_slot()` 自动扫到不压节点空位） |
| 插入 `901` | `Note` 用法说明，放在素材库下方 |
| 接线 | `128.CLIP→clip`、`119→vae`、`120→audio_vae`、`115.0→width`、`115.1→height`、`131.1→length`；**`902.素材库→900.media`**；`900.正向条件→126.BasicGuider.conditioning`、`900.音视频潜空间→125.SamplerCustomAdvanced.latent_image` |
| 清理 | 因此变空的「参考图1-6」「参考音频」两个分组被移除（`参数2` 里还有别的节点，保留） |

生成脚本 `dev/make_workflow_variant.py` 可重复执行（幂等：每次都从原始文件重新生成），
内含图结构校验：任一 link 的源/目标/槽位/回指不一致就直接报错，不会写出半坏的文件。
摆位用 `find_slot(size, anchor, others)` 逐 60px 向下扫空位，避免新节点压到老节点。

> UI 格式 JSON 的经验：V3 节点要同时写 `widgets_values`（按 schema 出 widget 的顺序）和
> `widgets_values_named`；被连线的 widget 要在 `inputs` 里多一条带 `widget:{name}` 的条目，
> link 的 `target_slot` 就是它在 `inputs` 里的下标。**可选输入（vae/audio_vae/media）在
> `object_info` 里排在 required 之后，但 widgets 顺序仍按 schema。**

```bash
python dev/make_workflow_variant.py
```

---

## 6. 已经验证过的部分

后台起了一个 GPU 空闲的 CPU 实例（端口 8299）做过真机验证：

* `/object_info/PixLionMediaBox`、`/object_info/PixLionPrompt`、`/object_info/PixLionMediaRefToVideo`
  都正常返回，分类 `🦁 PixLion Vault/素材` / `🦁 PixLion Vault/Vbox`；生成条件的 `media` / `vae` / `audio_vae` 出现在可选输入里
* `/pixlion/media/upload` 真上传 mp4 / wav / png，返回时长、分辨率、有无音轨
* `/pixlion/media/thumb` 视频抽帧返回 JPEG；`/view?type=input` 预览正常
* 路径穿越 `../../main.py` 被拦；`.txt` 后缀被拦
* `dev/_local_test.py`（**三节点链路 + 两种模式**）：素材库 execute → 素材库 dict → 提示词 / 生成条件 execute，
  解码裁剪（4s 视频切 1–3s → 49 帧）、音频切片（0.5–2s → 48000 采样）、
  `@` 编译、`ref_*` 四字典形状、上限校验、非法 `@` 拦截、**未接素材库时的中文报错**全部通过
* `dev/_local_test.py` 新增的模式用例（2026-12-10）：
  * 参考模式走 `ReferenceToVideo` 分支，`ref_*` 四字典齐全
  * 图生模式 2 图 → 走 `ImageToVideo` 分支，`first_frame` / `last_frame` 都是 `(1,480,640,3)`，`refs` 为空
  * 图生模式 1 图 → `last_frame=None`；0 图 → 两者皆 `None`（纯文生）
  * 图生模式提示词 `@图1 的女孩走向 @图2 的门` → `首帧的女孩走向 尾帧的门`
  * 图生模式引用 `@视频1` → 中文报错；缺 `vae` → 中文报错
  * 旧素材 dict（无 `mode`）→ 自动回落 `reference`
  * 图生模式 10 张图不拦截，只认首帧 + 尾帧（其余不参与）
  * 只给第 3 张标尾帧 → `first_frame=None`、`last_frame` 有值，`@图1` 编译成「尾帧」
  * 首帧标第 3 张、尾帧标第 1 张 → `@图1` 是首帧那张（按角色排序，不按列表顺序）
* `dev/_local_test.py` 新增的外部文本用例（2026-12-10）：
  * 传了 `prompt_text` → 编译走外部文本，框里的 `prompt` 被忽略，`prompt_source = external`
  * `prompt_text` 只有空格 → 回落用框里的，`prompt_source = local`
* `dev/_local_test.py` 新增的提示词节点用例（2026-12-10，拆节点后）：
  * 提示词节点吃素材库 → 编译结果与素材库**逐字相同**（`<Picture 1>` / `<Video 1>` / `<Audio 1>` / `<Audio 2>`）
  * 不接素材库写纯文本 → 原样输出；不接素材库却写 `@图1` → 中文报错
  * 图生模式的包 → `@图1 的女孩走向 @图2 的门` → `首帧的女孩走向 尾帧的门`
  * 生成条件接了 `prompt` → 传给内置节点的是外部文本，`prompt_source = external`
* 前端面板可视验证（`dev/_ui_preview.py`）：把真实 JS 塞进假 ComfyUI 环境并排渲染三列 ——
  素材库（参考 / 图生两种模式）+ 提示词节点；提示词那列 **@ 菜单是打开状态**，
  能直接看到 7 个候选（4 图 + 1 视频 + 1 原声 + 1 音频）和缩略图
* 前端自检（同脚本，结果写进 `document.title` 的 `SELFCHECK`）：
  `menuItems=7 / menuThumbs=6`（音频没图，用 🎵）、文本框 240px → 节点高度 +100、复原回原高度、
  素材库的提示词区默认 `hidden`、底部提示文案正确
* 前端 jsdom 冒烟：面板创建、卡片/编号 chip、双滑块裁剪、`@` 菜单插入、
  widget 同步、执行回显、五个原生 widget 全部隐藏
* **真浏览器端到端**（无头 Edge + 工作流副本）：
  * 39 节点加载，`902.素材库 → 900.media` 连线解析正确（`PIXLION_MEDIA` → `media` 槽）
  * 上传三件素材出卡片 + 缩略图，图片 `dur=0`、视频 `dur=4 audio=true`、音频 `dur=3`
  * 视频裁剪 0.5–2.5s → 卡片显示「时长 2.00s」，写进 `media_data` 为 `walk.mp4[0.5-2.5]`
  * `@` 菜单候选 `@图1 / @视频1 / @视频1原声 / @音频2`，三处引用全部插对
  * 最终提示词：`参考 @图1 的女孩，动作参考 @视频1 的声音参考 @视频1原声 `（无多余空格）
  * 编号与模型呈现顺序一致：`@图1=<Picture 1>`、`@视频1=<Video 1>`、`@视频1原声=<Audio 1>`、`@音频2=<Audio 2>`

**还没做的**：一次真实采样跑通（需要加载 H3 的 CLIP + 双 VAE，CPU 上太慢）。
图生模式的真机验证也还没做——尤其要确认接到实际模型时 `minimax_keyframes` 生效。


---

## 7. 已知限制 / 可以继续加的东西

* 参考图上限 9、视频 3、音频 3 —— 跟内置 `Autogrow` 的 `max` 对齐，超了直接报错。
  （图生模式例外：只认首帧 + 尾帧两张，多出来的不报错也不参与。）
* 视频裁剪后不足 5 帧（约 0.2s）会被拒；超过 15s 的部分会被内置节点截断（面板会给红色提示）。
* 音频面板目前没有波形图（要额外在前端解码音频，成本不值）；要的话可以后端返回一串峰值让前端画。
* 每个素材的尺寸/时长只展示、不可改；`video_max_edge` 是全局的，如果要按素材单独设，
  把 `video_max_edge` 挪进 `items[]` 里即可。
* 图生模式想「只生成尾帧」（只收束结尾、不指定开头）也能做：给那张图点成「尾帧」就行，
  首帧留空即可（`first_frame` 传 `None`）。
* 提示词节点的 `@` 编号是从上游素材库**前端实时读**的，所以：
  * 没接素材库时菜单只会提示你去接，不能凭空 `@`；
  * 素材库改了文件名/顺序，提示词节点里的 `@图1` 不会自动跟着改文本 —— 它只保证「编号对得上」，
    这和素材库里写提示词时是同一套规则。
* `@` 菜单里的视频缩略图要实时抽帧，素材特别多时第一次展开会有一点延迟（图片不受影响）。
* 目前只服务 MiniMax H3；要复用到别的模型（比如 Wan / LTX 的 reference），
  把 `nodes.py` 里两个 `.execute(...)` 换成对应节点、`prompt_compile.py` 换套标签规则就行，
  上传、裁剪、面板这些都能原样复用。
