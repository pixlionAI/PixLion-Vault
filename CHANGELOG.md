# 版本记录

## 编号规则

**编号空间 v0.0.1 ~ v9.9.99**：第一段 0–9，第二段 0–9，第三段 1–99。

- **打一次包 = 第三段 +1**，不打包的改动不占号（没有产物就没法回退，不该有版本号）。
- 满位往左进，左边满了继续往左：

  ```
  0.3.1 → 0.3.2 → … → 0.3.99 → 0.4.0 → … → 0.4.99 → 0.5.0
        → … → 0.9.99 → 1.0.0 → … → 9.9.99   ← 到顶
  ```

- **v9.9.99 之后没有下一个号**，`package.py` 会拒绝自动 +1（要人工决定怎么继续）。
- 当前起点 `0.3.1`；`0.0.1 ~ 0.3.0` 的号留给更早的未编号历史（`v0.3_20261210.zip` 那一批）。
- 条目末尾标 `⚠数据` = `media_data` 结构或 `PACK_VERSION` 变了，旧工作流可能需要重存。
- 包名 `PixLion-Vault_v<版本>.zip`（统一放在 `../PixLion-Packages/`，只留最新版；旧版由 `package.py` 自动归档到 `../PixLion_Backup_20261215/old_packages/`），**同版本号拒绝覆盖**（`dev/package.py` 会拦；
  `--force` 仅用于「这一轮还没交付、要重打」）。回退就是解压旧包覆盖 `custom_nodes` 里那一份。
- 版本号两处必须一致：`pyproject.toml` 的 `version` 与 `__init__.py` 的 `__version__`，打包时校验。

## 0.3.11 · 2026-12-19

- **打包产物目录整理**：`dev/package.py` 输出改到同级的 `../PixLion-Packages/`，文件名去掉日期（`PixLion-Vault_v<版本>.zip` / `PixLion-Vault交接包_v<版本>.zip`），目录只保留最新版，旧版自动归档到 `../PixLion_Backup_20261215/old_packages/`；仓库内 `dist/` 与根目录历史 zip 清出到归档。
- **改名 Vbox（全量，含节点 ID）**：子包目录 `pixlion_pro_h3/` → `pixlion_vbox/`，前端 `web/pro_h3/` → `web/vbox/`，前端文件 `pixlion_easy_h3_*.js` → `pixlion_easy_vbox_*.js`；路由 `/pixlion_easy_h3/*` → `/pixlion_easy_vbox/*`；提示词指南 `pixlion_h3_*` → `pixlion_vbox_*`；子包 `pyproject.toml` 包名 `pixlion-vbox`（2.1.0）。
- **节点 ID / 类名**：`PixLionH3*` → `PixLionVbox*`（19 个主链节点 + `PixLionVboxLlamaChat` / `PixLionVboxLlamaStorage`）；显示名 `PixLion H3 …` → `PixLion Vbox …`（`😶‍🌫️llama智能对话` 不变）；分类 `🦁 PixLion Vault/H3` → `🦁 PixLion Vault/Vbox`；`🦁 H3 生成条件（吃素材库）` 改为 `🦁 Vbox 生成条件（吃素材库）`，同归 `Vault/Vbox`。
- **内部标识同步**：`PIXLION_H3_*` → `PIXLION_VBOX_*`、`PixLion.H3*` 控件名 → `PixLion.Vbox*`、`PIXLION_EASY_H3_ALLOW_REMOTE*` → `PIXLION_EASY_VBOX_ALLOW_REMOTE*`。
- ⚠破坏性：旧工作流里的 H3 主链 / `😶‍🌫️llama智能对话` 节点会找不到，需替换为 `PixLionVbox*` 并重连；Vault 的素材库 / 提示词 / 生成条件节点 ID 未变，但生成条件分类归到 `Vault/Vbox`。

## 0.3.10 · 2026-12-15

- **移除重复的 H3 三库**：删除 `🖼️ H3图片库` / `🎵 H3音频库` / `🎬 H3视频库`（`PixLionH3AssetLibrary` / `PixLionH3AudioLibrary` / `PixLionH3VideoLibrary`）及对应前端 `web/pro_h3/pixlion_h3_asset_library.js`；素材库统一用 Vault 的 `🦁 图片库` / `🦁 音频库` / `🦁 视频库`（节点数 30 → 27）。
- **H3 主链兼容 Vault 素材包**：新增 `pixlion_pro_h3/media_bundle.py`，`PixLion H3 Setup` 与 `😶‍🌫️llama智能对话` 的素材口同时兼容 Vault 的包（`refs/keyframes`）和旧 H3 bundle（`images/videos/audios`）；`PixLion H3 Setup` 的 `@` 菜单同步改读 Vault 素材库的 `media_data`。⚠破坏性：旧工作流里的 H3 三库需替换为 `🦁 图片库 / 音频库 / 视频库` 并重连。

## 0.3.9 · 2026-12-15

- **llama 节点分类调整**：`😶‍🌫️llama智能对话` 从 `🦁 PixLion Vault/H3` 移到 `🦁 PixLion Vault/llm`，与 H3 主链节点区分；节点 ID `PixLionH3LlamaChat` 不变。

## 0.3.8 · 2026-12-15

- **llama 节点显示名缩短**：`😶‍🌫️ PixLion H3 llama 智能对话` → `😶‍🌫️llama智能对话`（与你原命名一致，标题更短）；节点 ID `PixLionH3LlamaChat` 不变，旧工作流不受影响。

## 0.3.7 · 2026-12-15

- **去掉 `ProH3` 内部标识**：节点 ID / 类名 `PixLionProH3LlamaChat` → `PixLionH3LlamaChat`，`PixLionProH3LlamaStorage` → `PixLionH3LlamaStorage`；readme、注释里的原 `PixLion-Pro-H3` 署名改成「原 H3 主链插件」。⚠破坏性：旧工作流中的 llama 节点需替换为 `PixLionH3LlamaChat` 并重连。

## 0.3.6 · 2026-12-15

- **节点显示名去 Pro-H3**：`😶‍🌫️llama智能对话 · Pro-H3` → `😶‍🌫️ PixLion H3 llama 智能对话`，与 H3 主链其它节点统一为 `PixLion H3 …` 风格；节点 ID `PixLionProH3LlamaChat` 不变，旧工作流不受影响。

## 0.3.5 · 2026-12-15

- **安装目录与包名改为 `PixLion-Vault`**：源码目录 `H:\workbuddy\GitHub\PixLion-Vault`，custom_nodes 下 junction 同名 `PixLion-Vault`（原 `PixLion_H3max` 已移除）；`pyproject.toml` 的 `name` 改为 `pixlion_vault`，打包/快照产出的 zip 顶层目录同步为 `PixLion-Vault/`。节点 ID、分类不受影响。

## 0.3.4 · 2026-12-15

- **品牌统一为三套**：`🦁 PixLion Vault`（本插件）+ 
  `🦁 PixLion-Toolbox` + `🦁 PixLion-API`。⚠破坏性：内部节点 ID / Python 类名 / 文件名 / 路由 / 前端脚本已彻底去掉旧品牌
  （H3 主链 `FeiHouEasyH3*` → `PixLionH3*`，独立素材库 `PixLionH3AssetLibrary/AudioLibrary/VideoLibrary` 不变）——**旧工作流需替换节点并重新连线**。
  - 分类树：`🦁 PixLion Vault/素材`（本包素材库/图片库/音频库/视频库/提示词/图片库转图像 + H3 三库，9 个）、
    `🦁 PixLion Vault/H3`（本包 H3 生成条件 + H3 主链 19 个 + llama 对话，21 个）；
    Toolbox 统一 `🦁 PixLion-Toolbox/…`（对齐修复归 `/性能与工具`）；API 二级分类去掉旧品牌字样，
    多轮对话 4 个节点标题改为 `PixLion-API …`（相关报错提示与前端 JS 同步）。
  - Pro-H3 界面旧品牌清理：提示词模板 4 项改为 `H3 人物替换 / H3 动作迁移`（中英文），
    旧显示名不再保留兼容别名；guide.md 文本、tooltip 中的旧品牌字样同步替换为 PixLion；
    控制台日志前缀 `[PixLion-Pro-H3]` → `[PixLion Vault]`；动作迁移分段默认输出前缀
    `PixLion_H3_motion/segment` → `PixLion_Vault_H3/motion/segment`（已保存工作流沿用自身存的值）。
  - 元数据/文档：`pyproject.toml` DisplayName 改为 `🦁 PixLion Vault`；README 标题与分类示例同步更新。
  - 合规署名保留：`LICENSE` / `NOTICE` / `LICENSES` 中对 PixLion-Toolbox、PixLion Easy H3 的版权声明不动。

- **PixLion-Pro-H3 整体并入本包**：原独立插件 `custom_nodes/PixLion-Pro-H3` 整套迁入
  `pixlion_pro_h3/` 子包（22 个 .py + `third_party/` + `locales/` + `prompt_guides/` + 文档），
  前端 10 个 JS 放进 `web/pro_h3/`（`WEB_DIRECTORY` 递归扫描，自动加载）。
  - 节点 ID **原样保留**（`PixLionH3*` 19 个 + `PixLionH3*AssetLibrary` 3 个 +
    `PixLionProH3LlamaChat`），分类统一为 `🦁 PixLion Vault/H3`（原 `🍭PixLion-Pro-H3`），旧工作流零改线。
  - 合并后本插件共 **30 个节点**：H3max 7 + Pro-H3 23；`NODE_CLASS_MAPPINGS` 由子包
    `update()` 合入，`__version__` 仍 0.3.3（未打包不占号）。
  - 子包里的 `install.py` / `install-local-llm.*` 仅作存档，ComfyUI 不会自动执行。
  - 原目录已移到 `D:\AI\ComfyUI-Pro2.4\_plugin_backups\_moved_from_custom_nodes_20261215\merge_20261215_022251\PixLion-Pro-H3_moved`
    （含 `workflow/` 示例与 `web/` 原件；放在 custom_nodes 外，避免被当成插件扫描），
    确认无误后可自行删除。
- **移除「🦁 节点排版配色」`PixLion_NodeStyler`**：整个 `ComfyUI-PixLion-NodeStyler` 插件
  改名为 `ComfyUI-PixLion-NodeStyler.disabled`（ComfyUI 不加载 `.disabled` 结尾目录），
  节点与浮动面板一起停用；要恢复把目录名改回去即可。
- **新增「🦁 图片库转图像」`PixLionImagesToImage`**：把 `🖼️图片库` / `🗂️素材库` 里的图片
  按顺序拆成 **9 个 IMAGE 输出（参考图1…参考图9）**，直接接 Qwen Image 文本编码节点的
  `参考图 1…N`（任何吃 IMAGE 的节点也行）。

  为什么必须加这个节点：图片库输出的是 `PIXLION_MEDIA` 素材包，Qwen 的参考图输入要的是
  `IMAGE` 张量，两种类型接不上；而 Qwen 内部是 `image[:1]`,一个口只认第一张，所以
  把整库打成一个批次也没用——必须一张一口。

  取图顺序：`refs.ref_images`（参考模式已解好的张量，直接复用）→ `items[].file`（图生视频 /
  首尾帧模式只解了首尾帧，这里按库里的顺序整库重读）→ `keyframes.first_frame / last_frame`。
  兼容 Pro-H3 素材库那套 `{"images": [张量…]}` 结构。库里没有的位置返回空，Qwen 会跳过。
  `_pack()` 的 items 顺手补了 `file` 字段，包自己仍是「已解好的张量」，不影响原有下游。

- **素材库节点只留两路输出**：`🦁 素材库` 删掉 `🖼️图片库 / 🎵音频库 / 🎬视频库` 三路
  （和 `🗂️素材库` 完全重复，白占节点高度），现在只输出
  **`📝提示词`（第 0 路，STRING）+ `🗂️素材库`（第 1 路，PIXLION_MEDIA）**。
  ⚠数据：输出索引变了（原来的 3/4 路变成 0/1 路），接过那三路的旧工作流会断线；
  要按类分开接时用独立的 `🦁 图片库 / 音频库 / 视频库` 节点。
  `dev/make_workflow_variant.py` 的接线槽位、`dev/_local_test.py` 的解包顺序同步改过。

- **素材库节点回归「三合一 + 单口」**：`🦁 素材库（上传 / 裁剪 / @素材）` 改名为 **`🦁 素材库`**，
  输出在原来四路之后**追加第 5 路 `🗂️素材库`**（三类素材 + 三份 refs 合并成的完整包，
  `merge_library_packs()` 重新编号，视频原声跟着视频走）。
  前四路 `🖼️图片库 / 🎵音频库 / 🎬视频库 / 📝提示词` 的索引与含义**一点没动**，旧工作流的线不受影响；
  需要一根线通吃时接 `🗂️素材库` 到「🦁 提示词」/「🦁 H3 生成条件」的 media 口即可。
  独立的 `🦁 图片库 / 音频库 / 视频库` 三个节点保留，两种接法随便选。

- **旧工作流的幽灵输出口自动裁掉**：素材库从 5 路改成 4 路后，之前存过的工作流里那个节点
  仍带着第 5 个插槽，刷新后显示成「🖼️图片库 / 🎵音频库 / 🎬视频库 / 📝提示词 / 🎬视频库」
  （最后一个就是旧版残留）。`onConfigure` 里按 `nodeData.output_name.length` 把超出定义、
  且没有连线的尾部输出口 `removeOutput()` 掉，旧图不用手动重加节点。

- **槽位拖拽改用 pointer 事件（修「图片拖不动」）**：以前靠 HTML5 `dataTransfer` + `draggable`，
  在 ComfyUI 的 DOM widget 里原生拖拽会被画布吞掉，`dragover` 拿不到自定义类型，往下冒泡到
  分区级的「外部文件拖放」处理器后什么也不做 —— 表现就是拖了没反应。
  改为 `pointerdown/move/up` 自己做：移动超过 8px 才算拖，出现跟随光标的缩略图幽灵（`pl-ghost`），
  用 `elementFromPoint` 命中槽位并高亮，松手即替换；没拖动仍走原来的点击插引用（350ms 内忽略 click，
  防止放手时误插 `@图N`、误开选文件框）。外部文件直接拖到槽位也支持，存好后自动占住该槽位。
- **首尾帧槽位加高**：`.pl-slot` 132px → **196px**（`SLOTS_H` 138 → 202），预览更大；
  **图生视频**只有一个满宽槽位，预览再给到 **300px**（`.pl-slots[data-count="1"] .pl-slot`，
  `SLOTS_H_I2V = 306`）。面板最小高度按模式取对应常量，节点会自动长高到不裁切。

- **素材库拆成三个节点**：`🦁 图片库` / `🦁 音频库` / `🦁 视频库`（节点 ID `PixLionImageLibrary` /
  `PixLionAudioLibrary` / `PixLionVideoLibrary`）。每个节点只收一类素材、只渲染自己那一个分区，
  上传按钮与可选文件类型也各自限定；图片库保留「图生 / 首尾帧」模式，视频库保留长边上限。
- **提示词 / 生成条件改为三路输入**：`🖼️图片库`、`🎵音频库`、`🎬视频库` 各自可选，内部按出现顺序
  合并并**重新编号**（视频原声跟着自己的视频走，不会错位）。提示词 / 生成条件节点上的 `media`
  单口仍保留，只为兼容别的节点（如单库节点）直接喂进来的包。
- `media_data` 结构与 `PACK_VERSION` 均未变；单库节点只存本类素材，复制粘贴不会串类型。
- **三合一素材库固定为四路输出**：`🖼️图片库` → `🎵音频库` → `🎬视频库` → `📝提示词`，每个口都带图标。
  原 `素材库`（完整包）与无图标的 `提示词` 两口**已移除**，`execute` 只返回这三个分类包 + 编译好的文本；
  拼完整包 / 合并 refs 那段没有出口了，一并删掉（少算一遍编号）。
  ⚠️ 旧工作流接在 `素材库` 上的线要改接 `🖼️图片库` 等分类口。
- **模式拆成三个**：`图生视频`（1 张图当首帧）/ `首尾帧`（固定两个槽位）/ `参考生视频`（图 ≤9 / 视频 ≤3 / 音频 ≤3）。
  - 后端 `prompt_compile`：`MODE_I2V="i2v"` / `MODE_KEYFRAMES="keyframes"` / `MODE_REFERENCE="reference"`，
    新增 `is_keyframe_mode()`；旧值 `image` 与 `图生 / 首尾帧` 统一落到 `keyframes`（1 图时行为与旧版一致），
    旧工作流不改也能跑。`pick_keyframes(items, mode)` 在 `i2v` 下只返回首帧，尾帧恒为 None。
  - 前端：三个模式按钮；`图生视频` / `首尾帧` 时图片区顶部出现**固定槽位**（1 个 / 2 个），
    把下方图片池里的任意一张**拖进槽位即替换**，空槽位点击可直接选图（上传完自动入槽）。
  - 图生视频 / 首尾帧模式下不再解参考图：图片包只解 `first_frame`（+ `last_frame`），音视频包返回空包。
- **图片库缩略图尺寸**：曾试过放大到固定 300px 列（`thumb: 300` + `[data-thumb]` 规则，高度 420），
  经试用后**已回退**，恢复为与三合一素材库一致的 `minmax(120px, 1fr)` 自适应小卡、高度 372。
  代码里不再有 `thumb` / `data-thumb` / 固定 300px 列。

## 0.3.3 · 2026-12-10

- **首尾帧角标改成左上角实心药丸**：原来在缩略图底部通栏、半透明深底 + 浅字、9.5px，压在照片上
  几乎认不出。现在实心 `#4AEC85`（首帧）/ `#DE942D`（尾帧）+ 深色字、11px/600，色值取样自
  MiniMaxH3Director。三态保留但不都填实：已指定 = 实心，自动挑的 = 只描边，未参与 = 常态只有
  一个 `＋`、悬停才展开「首/尾」。
- **`@图N` 徽标从左上都到左下**：让出左上角给角色标签，字号 9.5 → 11px，字体栈改成 `Consolas`
  优先（等宽变量字体小字号下 `@` 内圈会糊成实心点）。
- 分区标题提示「点缩略图**底部**的「首/尾」指定」跟着改成「左上角」。
- 无功能 / 数据变化，`media_data` 结构与旧工作流兼容。

## 0.3.2 · 2026-12-10

- 编号规则定稿：`v0.0.1 ~ v9.9.99`，三段各自满位往左进（`0.3.99 → 0.4.0 → 0.9.99 → 1.0.0`），
  `v9.9.99` 封顶。`package.py` 的 `next_version()` 与之对齐，到顶时拒绝自动 +1。无功能改动。

## 0.3.1 · 2026-12-10

- **修：素材库节点拖大之后拖不回去**。litegraph 拖拽缩放时把 `node.computeSize()[1]` 当**下限**
  （`max(computeSize, 拖到的值)`），而 DOM widget 的 `computeSize` 返回的是「当前面板高度」
  —— 为了让面板铺满节点 —— 于是节点一拖大，下限就跟着变成当前高度，再也缩不回去。
  现在 `node.computeSize` 交出去的是**内容最小高度**，面板该铺多满仍由 `domWidget.computeSize` 决定。
- 版本体系落地：`package.py` 拒绝同名覆盖、校验两处版本号一致、`__init__.py` 暴露 `__version__`，
  新增本文件并随包发布。

## 0.3.0 · 2026-12-10（未编号期，同名包被覆盖过三次，只剩最后一版）

- 提示词拆成独立节点 `🦁 提示词（@素材）`；`@` 菜单带缩略图；素材库面板去掉提示词区。
  ⚠数据 `media_data.items` 新增 `id` / `keepAudio` / `hasAudio`
- 三个「＋ 图片 / ＋ 音频 / ＋ 视频」按钮按素材类型上色（橙 / 蒂芙尼蓝 / 紫）。
- 面板跟随节点缩放（图片区改 grid）；首尾帧可手工指定；提示词框内引用胶囊带缩略图。
  ⚠数据 `media_data.items` 新增 `role`（`"first"` / `"last"` / `""`）

## 0.3.0 之前

见 `dist/接管记录.md` 与 `.workbuddy/archive/` 里的快照。
