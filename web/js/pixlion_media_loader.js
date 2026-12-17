/**
 * PixLion 素材库 · 节点前端
 *  - 三分区：图片 / 音频 / 视频，各自独立上传、独立滚动
 *  - 三个模式：「图生视频」1 张图当首帧（0 图 = 文生）；
 *              「首尾帧」顶部固定两个槽位（首帧 + 尾帧），把图片拖进槽位即可替换；
 *              「参考生视频」图 ≤9 / 视频 ≤3 / 音频 ≤3 全部按编号参与（数字人 = +1 图 +1 音频）
 *      切换模式不删素材，只把不参与的分区置灰，切回来立刻恢复
 *  - 视频、音频双滑块裁剪时长（0.05s 精度）
 *  - 提示词 textarea 里输入 @ 弹出素材菜单，插入 @图1 / @视频1 / @视频1原声 / @音频1
 *
 * 数据全部存在原生 widget 里（mode、prompt、media_data、video_max_edge、append_legend），
 * 因此保存 / 加载 / 复制粘贴都由 ComfyUI 自己处理，DOM 面板只是它的可视外壳。
 */

const { app } = window.comfyAPI.app;
const { api } = window.comfyAPI.api;

const NODE_CLASS = "PixLionMediaBox";
const STYLE_ID = "pixlion-media-loader-style";
const UI_WIDGET = "pixlion_media_ui";

/**
 * 每个节点类型渲染哪些分区、哪些控件。
 * 三库拆开之后，图片库只显示图片分区，音频库只有音频，视频库只有视频；
 * 旧的三合一素材库保持原样（全部分区 + 提示词），旧工作流不受影响。
 */
const LIBRARY_PROFILES = {
  PixLionMediaBox: {
    title: "🦁 素材库",
    kinds: ["image", "audio", "video"],
    mode: true, edge: true, legend: true, prompt: true, height: 500,
  },
  PixLionImageLibrary: {
    title: "🦁 图片库",
    kinds: ["image"],
    mode: true, edge: false, legend: false, prompt: false, height: 372,
  },
  PixLionAudioLibrary: {
    title: "🦁 音频库",
    kinds: ["audio"],
    mode: false, edge: false, legend: false, prompt: false, height: 252,
  },
  PixLionVideoLibrary: {
    title: "🦁 视频库",
    kinds: ["video"],
    mode: false, edge: true, legend: false, prompt: false, height: 268,
  },
};

/* ---------------------------------------------------------------- 常量 */

// 三个模式：图生视频（1 张）/ 首尾帧（固定两槽）/ 参考生视频（图 ≤9）
const MODE_I2V = "i2v";
const MODE_KEYFRAMES = "keyframes";
const MODE_REFERENCE = "reference";
const MODE_LABELS = { i2v: "图生视频", keyframes: "首尾帧", reference: "参考生视频" };
const MODE_ORDER = [MODE_I2V, MODE_KEYFRAMES, MODE_REFERENCE];
const MODE_BY_LABEL = {
  图生视频: MODE_I2V,
  首尾帧: MODE_KEYFRAMES,
  参考生视频: MODE_REFERENCE,
  // 旧工作流里存的合并模式，统一落到「首尾帧」（1 张图时行为与旧版一致）
  "图生 / 首尾帧": MODE_KEYFRAMES,
  image: MODE_KEYFRAMES,
};
const MODE_BACKEND = {
  i2v: "MiniMaxH3ImageToVideo",
  keyframes: "MiniMaxH3ImageToVideo",
  reference: "MiniMaxH3ReferenceToVideo",
};
/** 图生视频 / 首尾帧都走图生分支：只吃图片，不产生 <Picture> 标签。 */
const isKeyframeMode = (mode) => mode === MODE_I2V || mode === MODE_KEYFRAMES;

const KIND_LABEL = { image: "图片", video: "视频", audio: "音频" };
const KIND_EXTS = {
  image: ["jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"],
  video: ["mp4", "mov", "mkv", "webm", "avi", "m4v"],
  audio: ["wav", "mp3", "m4a", "aac", "flac", "ogg", "opus"],
};

const SECTION_ORDER = ["image", "audio", "video"];
const SECTION_META = {
  image: { title: "🖼 图片", exts: "jpg · png · webp", limit: 9 },
  audio: { title: "🎵 音频", exts: "wav · mp3 · m4a", limit: 3 },
  video: { title: "🎬 视频", exts: "mp4 · mov · mkv", limit: 3 },
};

const MAX_KEYFRAMES = 2;
const MAX_SECONDS = 15;
/** 图生视频 / 首尾帧顶部槽位区占的高度（槽位 196 + 间距），算面板最小高度时加上 */
const SLOTS_H = 202;
/** 图生视频只有一个满宽槽位，预览给得更大（槽位 300 + 间距） */
const SLOTS_H_I2V = 306;
// 提示词区已经拆到独立的「🦁 提示词」节点，这里只在上方素材区的高度上取整
const UI_HEIGHT = 500;

// 提示词框高度：0 表示用 CSS 默认值（min-height），拖过就记在 node.properties 里
const PROMPT_H_MIN = 56;
const PROMPT_H_MAX = 520;
const PROMPT_H_KEY = "pixlionPromptHeight";

/* ---------------------------------------------------------------- 小工具 */

const getWidget = (node, name) => node.widgets?.find((w) => w.name === name);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, Number(v) || 0));
const fmt = (v) => `${(Number(v) || 0).toFixed(2)}s`;
const makeId = () => `m_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function kindFromName(name) {
  const ext = String(name || "").split(".").pop().toLowerCase();
  for (const [kind, exts] of Object.entries(KIND_EXTS)) {
    if (exts.includes(ext)) return kind;
  }
  return null;
}

function mediaUrl(file) {
  const parts = String(file || "").replace(/\\/g, "/").split("/");
  const filename = parts.pop();
  return api.apiURL(
    `/view?filename=${encodeURIComponent(filename)}&subfolder=${encodeURIComponent(parts.join("/"))}&type=input`
  );
}

function thumbUrl(item, at) {
  const t = at ?? item.start ?? 0;
  return api.apiURL(
    `/pixlion/media/thumb?file=${encodeURIComponent(item.file)}&kind=${item.kind}&t=${encodeURIComponent(t.toFixed?.(2) ?? t)}`
  );
}

/* ------------------------------------------------------------------ 样式 */

function injectStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = `
  .pl-root { display:flex; flex-direction:column; gap:7px; height:100%; padding:8px; box-sizing:border-box;
    color:var(--fg-color,#222); font:12.5px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; overflow:hidden;
    background:rgba(128,128,128,.07); border-radius:8px; }
  .pl-root * { box-sizing:border-box; }
  /* 作者样式里的 display 会盖掉 UA 的 [hidden]{display:none}，
     .pl-prompt 写了 display:flex 之后 hidden 属性就失效了，这里必须显式兜一层 */
  .pl-root [hidden] { display:none !important; }
  .pl-root button { font:inherit; cursor:pointer; border-radius:6px; border:1px solid rgba(128,128,128,.45);
    background:rgba(128,128,128,.10); color:inherit; padding:2px 8px; transition:background .12s; }
  .pl-root button:hover { background:rgba(128,128,128,.22); }
  .pl-root button:disabled { opacity:.5; cursor:default; }

  /* 顶栏 */
  .pl-head { display:flex; align-items:center; gap:7px; }
  .pl-brand { font-weight:700; font-size:13px; }
  .pl-count { color:#888; font-size:11.5px; margin-left:auto; }

  /* 模式切换 */
  .pl-modebar { display:flex; align-items:center; gap:8px; padding:4px 6px; border-radius:7px;
    border:1px solid rgba(128,128,128,.26); background:rgba(128,128,128,.06); }
  .pl-seg { display:flex; gap:2px; padding:2px; border-radius:6px; background:rgba(128,128,128,.18); }
  .pl-seg button { border:none; background:transparent; padding:2px 10px; border-radius:5px;
    font-size:11.5px; color:#999; white-space:nowrap; }
  .pl-seg button:hover { background:rgba(128,128,128,.16); }
  .pl-seg button.on { background:#3b6fa8; color:#f2f8ff; font-weight:600; }
  .pl-backend { margin-left:auto; font:10px/1.3 ui-monospace,Consolas,monospace; color:#8a8a8a;
    background:rgba(128,128,128,.12); border-radius:4px; padding:1px 5px; white-space:nowrap; }

  .pl-msg { font-size:11.5px; padding:3px 7px; border-radius:6px; display:none; }
  .pl-msg.show { display:block; }
  .pl-msg.err { background:rgba(220,60,60,.16); color:#c0392b; }
  .pl-msg.ok { background:rgba(40,160,90,.16); color:#1e8449; }

  .pl-opts { display:flex; align-items:center; gap:14px; flex-wrap:wrap; font-size:11.5px; color:#8a8a8a; }
  .pl-opts label { display:flex; align-items:center; gap:5px; }
  .pl-edge { width:64px; background:rgba(128,128,128,.14); color:inherit;
    border:1px solid rgba(128,128,128,.28); border-radius:5px; padding:1px 4px; font-size:11.5px; }

  /* 三个分区 */
  /* min-height 不能是 0：提示词框被拖高时会先把分区压没，看着像素材全没了 */
  .pl-sections { flex:1 1 auto; min-height:84px; overflow-y:auto; display:flex; flex-direction:column; gap:6px; }
  .pl-sec { flex:1 0 auto; border:1px solid rgba(128,128,128,.24); border-radius:8px; padding:5px 6px 6px;
    background:rgba(128,128,128,.05); transition:opacity .15s, border-color .15s; }
  .pl-sec.off { background:rgba(128,128,128,.02); border-color:rgba(128,128,128,.14); }
  .pl-sec.dragover { border-color:#4a90e2; background:rgba(74,144,226,.10); }
  .pl-sec-head { display:flex; align-items:center; gap:6px; margin-bottom:5px; min-height:18px; line-height:1.5; }
  .pl-sec-title { font-size:11.5px; font-weight:700; }
  .pl-sec.off .pl-sec-title { color:#8a8a8a; }
  .pl-sec-count { font-size:10.5px; color:#8a8a8a; font-variant-numeric:tabular-nums; }
  .pl-sec-desc { font-size:10px; color:#999; }
  .pl-sec-note { font-size:10px; color:#c9873a; margin-left:2px; }
  /* 三个「＋」按钮按素材类型上色：图片橙 #FF6600 / 音频蒂芙尼蓝 #0ABAB5 / 视频紫 #7B61FF。
     颜色只定义在分区上（--kind），按钮引用它 —— 想换色改下面三行就够，不用碰按钮。
     选择器必须写成 .pl-sec .pl-add（0,2,0），只写 .pl-add（0,1,0）会被 .pl-root button（0,1,1）盖掉。 */
  .pl-sec { --kind:rgba(128,128,128,1); }
  .pl-sec[data-kind=image] { --kind:#FF6600; }
  .pl-sec[data-kind=audio] { --kind:#0ABAB5; }
  .pl-sec[data-kind=video] { --kind:#7B61FF; }
  .pl-add { margin-left:auto; font-size:11px; font-weight:600; }
  .pl-sec .pl-add { color:var(--kind);
    color:color-mix(in srgb, var(--kind) 74%, var(--fg-color,#d8d8d8));
    background:color-mix(in srgb, var(--kind) 22%, transparent);
    border:1px solid color-mix(in srgb, var(--kind) 62%, rgba(128,128,128,.4)); }
  .pl-sec .pl-add:hover { background:color-mix(in srgb, var(--kind) 38%, transparent);
    border-color:var(--kind); }
  .pl-sec .pl-add:active { background:color-mix(in srgb, var(--kind) 54%, transparent); }
  .pl-sec.off .pl-add { opacity:.45; }
  .pl-off-tag { margin-left:auto; font-size:10px; color:#8a8a8a;
    border:1px solid rgba(128,128,128,.24); border-radius:5px; padding:1px 6px; }

  /* 图生视频 / 首尾帧：顶部固定槽位。图生视频 1 个（占满），首尾帧 2 个并排。
     槽位是拖放目标：把下面图片池里的图拖上来就替换，点空槽可以直接选文件 */
  .pl-slots { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr));
    gap:6px; padding:0 0 6px; }
  .pl-slots[hidden] { display:none; }
  .pl-slots[data-count="1"] { grid-template-columns:minmax(0, 1fr); }
  /* 图生视频只有一个槽位，占满整宽，预览高度再给大一些（首尾帧两个并排仍用 196） */
  .pl-slots[data-count="1"] .pl-slot { height:300px; }
  .pl-slot { position:relative; display:flex; flex-direction:column; gap:4px; height:196px;
    padding:6px; border-radius:8px; border:1px dashed rgba(128,140,160,.4);
    background:rgba(255,255,255,.035); cursor:pointer; }
  .pl-slot:hover { border-color:rgba(128,140,160,.7); }
  .pl-slot.over { border-color:rgba(79,209,197,.95); background:rgba(79,209,197,.13);
    border-style:solid; }
  .pl-slot-label { position:absolute; left:6px; top:6px; z-index:2; font-size:10px;
    padding:1px 5px; border-radius:4px; font-weight:600;
    color:#8ff0b6; background:rgba(10,26,18,.82); }
  .pl-slot[data-slot="last"] .pl-slot-label { color:#f0c48a; background:rgba(28,20,8,.82); }
  .pl-slot-del { position:absolute; right:5px; top:5px; z-index:2; width:15px; height:15px;
    display:flex; align-items:center; justify-content:center; border-radius:4px;
    font-size:11px; line-height:1; color:rgba(225,235,245,.85);
    background:rgba(0,0,0,.55); border:1px solid rgba(255,255,255,.18); }
  .pl-slot-del:hover { color:#fff; background:rgba(200,60,60,.85); }
  .pl-slot-thumb { flex:1; min-height:0; display:flex; align-items:center; justify-content:center;
    border-radius:6px; overflow:hidden; background:rgba(0,0,0,.34); }
  .pl-slot-thumb img { width:100%; height:100%; object-fit:contain; display:block; }
  .pl-slot-ph { font-size:19px; color:rgba(200,215,235,.45); }
  .pl-slot-name { font-size:10px; color:rgba(215,225,240,.8); white-space:nowrap;
    overflow:hidden; text-overflow:ellipsis; text-align:center; }
  .pl-img.dragging { opacity:.5; }
  /* 拖拽时跟着鼠标走的小幽灵（缩略图），pointer-events:none 才不会挡住命中检测 */
  .pl-ghost { position:fixed; z-index:10000; width:132px; height:132px; margin:0;
    transform:translate(-50%, -50%); pointer-events:none; border-radius:8px; overflow:hidden;
    border:1px solid rgba(79,209,197,.9); box-shadow:0 10px 28px rgba(0,0,0,.6); opacity:.94; }
  .pl-ghost img { width:100%; height:100%; object-fit:contain; background:rgba(0,0,0,.55); }
  /* 自定义拖拽的卡：禁掉浏览器原生拖拽与触摸滚动干扰 */
  .pl-img[data-drag="1"] { touch-action:none; -webkit-user-drag:none; user-select:none; cursor:grab; }
  .pl-img[data-drag="1"] .pl-img-thumb img { -webkit-user-drag:none; user-select:none; }

  .pl-sec-body { display:flex; gap:6px; }
  /* 图片区：版式对齐 Pro 素材库 —— 卡片等宽、正方形、图片 contain 完整显示不裁切。
     列宽下限 120px：节点窄时 2 列大卡，拉宽后自动 3~4 列，不会再出现 80px 的小方块 */
  .pl-sec-body[data-kind=image] { display:grid; gap:6px; align-content:start;
    grid-template-columns:repeat(auto-fill, minmax(120px, 1fr)); }
  .pl-sec-body[data-kind=image] > .pl-empty-sm { grid-column:1 / -1; }
  .pl-sec-body[data-kind=audio], .pl-sec-body[data-kind=video] { flex-direction:column; }
  /* 空态框跟着分区一起长，节点拉高时不会缩成顶端一条 */
  .pl-sec-body > .pl-empty-sm { flex:1 1 auto; display:flex; align-items:center; justify-content:center; }
  .pl-sec.off .pl-sec-body { opacity:.34; pointer-events:none; filter:grayscale(.6); }

  .pl-empty-sm { width:100%; padding:9px 8px; text-align:center; font-size:10.5px; color:#999;
    border:1px dashed rgba(128,128,128,.34); border-radius:7px; background:rgba(128,128,128,.03); }

  /* 图片缩略卡：宽度由 grid 单元格决定（随面板变），高度用 aspect-ratio 跟着走。
     正方形卡 + contain 是 Pro 素材库的版式：横竖图都完整显示，整排卡片高度一致 */
  .pl-img { width:auto; min-width:0; cursor:pointer; }
  .pl-img.dim { opacity:.4; }
  .pl-img-thumb { position:relative; width:100%; aspect-ratio:1 / 1; border-radius:7px; overflow:hidden;
    background:rgba(0,0,0,.35); border:1px solid rgba(255,255,255,.12);
    transition:border-color .15s ease; }
  .pl-img:hover .pl-img-thumb { border-color:rgba(79,209,197,.55); }
  .pl-img-thumb img { width:100%; height:100%; object-fit:contain; display:block; }
  .pl-img-thumb .pl-ph { display:flex; align-items:center; justify-content:center; height:100%; font-size:19px; }
  /* @图N：挪到左下角，把左上角让给「首帧 / 尾帧」。深底浅字 + 细描边，压在照片上也认得出。
     Consolas 排在 ui-monospace 前面：小字号下 @ 的圈更容易看清，等宽变量字体糊成一团。 */
  .pl-badge { position:absolute; left:4px; bottom:4px; font:600 11px/1.3 Consolas,ui-monospace,monospace;
    color:#eaf3ff; background:rgba(8,16,26,.84); border:1px solid rgba(120,160,200,.34);
    border-radius:5px; padding:2px 5px; letter-spacing:0; }
  .pl-del { position:absolute; right:3px; top:3px; width:15px; height:15px; line-height:13px; text-align:center;
    border-radius:50%; font-size:11px; color:#eee; background:rgba(20,20,20,.7);
    border:1px solid rgba(255,255,255,.2); cursor:pointer; }
  .pl-del:hover { background:rgba(190,50,50,.85); }
  /* 首帧 / 尾帧：左上角实心药丸，深色字压亮底。以前是底部半透明深条 + 浅字，
     底和字都往背景靠，放大字号也还是糊的。图生模式下点一下循环 无 → 首帧 → 尾帧 → 无。 */
  .pl-role { position:absolute; left:4px; top:4px; display:inline-block;
    font:600 11px/1.25 -apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;
    letter-spacing:.4px; padding:3px 7px; border-radius:5px; cursor:pointer; white-space:nowrap;
    color:#0c1a12; background:#4AEC85; box-shadow:0 1px 3px rgba(0,0,0,.45); }
  .pl-role:hover { filter:brightness(1.12); }
  .pl-role.last { color:#20160a; background:#DE942D; }
  /* auto = 没手工指定、按顺序自动挑的：只描边不填实，和「已指定」差一档才看得出谁是你选的 */
  .pl-role.auto { color:#8ff0b6; background:rgba(10,26,18,.72); box-shadow:none;
    border:1px solid rgba(74,236,133,.75); padding:2px 6px; }
  .pl-role.auto.last { color:#f0c48a; background:rgba(28,20,8,.72); border-color:rgba(222,148,45,.8); }
  /* none = 这张没参与首尾帧。素材库常有十几张，常态必须极淡，不然全是噪音 */
  .pl-role.none { color:rgba(210,225,240,.6); background:rgba(10,18,28,.55); box-shadow:none;
    font-weight:500; border:1px solid rgba(140,165,190,.3); padding:2px 6px; }
  /* 常态只留一个「＋」，悬停才展开「首/尾」——十几张图每张都挂三个字会盖掉半张缩略图 */
  .pl-role.none i { font-style:normal; display:none; }
  .pl-img:hover .pl-role.none { color:#e6f0fa; background:rgba(20,32,46,.92);
    border-color:rgba(150,180,210,.62); }
  .pl-img:hover .pl-role.none i { display:inline; margin-left:1px; }
  .pl-sec.off .pl-role { cursor:default; }
  .pl-img-name { margin-top:2px; font-size:9.5px; color:#999; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }

  /* 音频 / 视频卡 */
  .pl-card { display:grid; grid-template-columns:56px 1fr auto; gap:8px; align-items:center;
    padding:5px; border-radius:7px; background:rgba(128,128,128,.09); border:1px solid transparent; }
  .pl-card:hover { border-color:rgba(128,128,128,.35); }
  .pl-thumb { width:56px; height:42px; border-radius:5px; overflow:hidden; background:rgba(0,0,0,.28);
    display:flex; align-items:center; justify-content:center; position:relative; flex:0 0 56px; }
  .pl-thumb img { width:100%; height:100%; object-fit:cover; display:block; }
  .pl-thumb .pl-ph { font-size:17px; }
  .pl-info { min-width:0; }
  .pl-name { font-weight:600; font-size:11.5px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .pl-sub { font-size:10.5px; color:#8a8a8a; display:flex; gap:6px; flex-wrap:wrap; }
  .pl-tag { font-family:ui-monospace,Consolas,monospace; color:#2f7ad6; }
  .pl-ops { display:flex; gap:4px; }
  .pl-ops button { padding:1px 6px; font-size:11px; }
  .pl-trim { grid-column:1/-1; display:flex; flex-direction:column; gap:6px; padding:5px 2px 2px; }
  .pl-railwrap { position:relative; height:22px; }
  .pl-rail { position:absolute; left:0; right:0; top:9px; height:4px; border-radius:3px; background:rgba(128,128,128,.35); }
  .pl-fill { position:absolute; top:9px; height:4px; border-radius:3px; background:#4a90e2; }
  .pl-railwrap input[type=range] { position:absolute; left:0; width:100%; top:2px; height:18px;
    -webkit-appearance:none; appearance:none; background:transparent; pointer-events:none; margin:0; }
  .pl-railwrap input[type=range]::-webkit-slider-thumb { -webkit-appearance:none; pointer-events:auto;
    width:13px; height:13px; border-radius:50%; background:#fff; border:2px solid #4a90e2; cursor:ew-resize;
    box-shadow:0 1px 3px rgba(0,0,0,.35); }
  .pl-railwrap input[type=range]::-moz-range-thumb { pointer-events:auto; width:11px; height:11px;
    border-radius:50%; background:#fff; border:2px solid #4a90e2; cursor:ew-resize; }
  .pl-nums { display:flex; align-items:center; gap:8px; flex-wrap:wrap; font-size:11px; color:#8a8a8a; }
  .pl-nums input[type=number] { width:62px; font:inherit; padding:1px 4px; border-radius:4px;
    border:1px solid rgba(128,128,128,.45); background:rgba(128,128,128,.14); color:inherit; }
  .pl-len { color:#4a90e2; font-weight:600; }
  .pl-keep { display:flex; align-items:flex-start; gap:5px; font-size:11px; color:#8a8a8a;
    white-space:normal; line-height:1.45; min-width:0; }
  .pl-keep input { margin-top:2px; flex:0 0 auto; }
  .pl-quick { display:flex; gap:5px; }
  .pl-quick button { font-size:10.5px; padding:1px 7px; }

  /* 提示词 */
  .pl-prompt { flex:0 0 auto; display:flex; flex-direction:column; gap:5px; }
  .pl-prompt-head { display:flex; align-items:center; gap:8px; font-weight:700; font-size:12px; min-height:17px; }
  .pl-prompt-head > span:first-child { flex:0 0 auto; white-space:nowrap; }
  .pl-tip { flex:1 1 auto; min-width:0; font-weight:400; font-size:10.5px; color:#999;
    white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .pl-ext { flex:0 0 auto; font-weight:400; font-size:10px; color:#c9873a; white-space:nowrap;
    border:1px solid rgba(200,150,60,.42); background:rgba(200,150,60,.12);
    border-radius:5px; padding:0 6px; }
  .pl-wrap { position:relative; }
  /* 原生 resize 只有右下角那一小块把手，太难抓，改成整条底边可拖（见 .pl-grip） */
  .pl-ta { display:block; width:100%; min-height:56px; max-height:520px; resize:none; overflow:auto;
    padding:6px 8px; border-radius:7px;
    border:1px solid rgba(128,128,128,.45); background:rgba(128,128,128,.14); color:inherit;
    font:12px/1.55 ui-monospace,Consolas,"Courier New",monospace; outline:none; }
  .pl-ta:focus { border-color:#4a90e2; box-shadow:0 0 0 2px rgba(74,144,226,.18); }
  .pl-ta[readonly] { cursor:default; border-style:dashed; opacity:.85; }
  .pl-ta[readonly]:focus { border-color:rgba(128,128,128,.45); box-shadow:none; }
  /* 整条底边的拖拽把手：命中区 11px，够好抓，视觉上只是一条细线 */
  .pl-grip { height:11px; margin-top:-3px; cursor:ns-resize; display:flex; align-items:center;
    justify-content:center; touch-action:none; }
  .pl-grip::before { content:""; width:44px; height:3px; border-radius:2px;
    background:rgba(128,128,128,.45); transition:background .12s, width .12s; }
  .pl-grip:hover::before, .pl-grip.on::before { background:#4a90e2; width:64px; }
  .pl-at { position:absolute; left:6px; right:6px; bottom:calc(100% + 4px); max-height:180px; overflow:auto;
    background:var(--comfy-menu-bg,var(--bg-color,#fff)); border:1px solid rgba(128,128,128,.5); border-radius:7px;
    box-shadow:0 8px 24px rgba(0,0,0,.28); z-index:60; padding:3px; }
  .pl-at-item { display:flex; gap:8px; align-items:center; padding:4px 7px; border-radius:5px; cursor:pointer; }
  .pl-at-item.active, .pl-at-item:hover { background:rgba(74,144,226,.2); }
  .pl-at-item b { font-family:ui-monospace,Consolas,monospace; color:#2f7ad6; font-weight:700; }
  .pl-at-item span { font-size:11px; color:#888; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .pl-chips { display:flex; gap:5px; flex-wrap:wrap; }
  .pl-chip { font-size:10.5px; padding:1px 7px; border-radius:999px; cursor:pointer;
    border:1px solid rgba(74,144,226,.5); background:rgba(74,144,226,.12); color:#2f7ad6; }
  .pl-chip em { font-style:normal; color:#888; margin-left:4px; }
  .pl-chip:hover { background:rgba(74,144,226,.26); }
  .pl-chip.plain { border-color:rgba(200,150,60,.5); background:rgba(200,150,60,.12); color:#b5842f; }
  .pl-out { font-size:10.5px; color:#8a8a8a; max-height:46px; overflow:auto; white-space:pre-wrap;
    border-left:2px solid rgba(74,144,226,.5); padding-left:7px; }
  /* 提示词拆出去之后，这里只留一句去向提示；旧工作流带内联提示词时变成橙色提醒 */
  .pl-note { flex:0 0 auto; font-size:10.5px; line-height:1.5; color:#8a8a8a; }
  .pl-note.warn { color:#c9873a; }
  `;
  document.head.appendChild(style);
}

/* ------------------------------------------------------------------ 面板 */

class MediaLoaderUI {
  constructor(node, root) {
    this.node = node;
    this.root = root;
    this.profile = LIBRARY_PROFILES[node.type] || LIBRARY_PROFILES[NODE_CLASS];
    this.items = [];
    this.mode = MODE_REFERENCE;
    this.expanded = new Set();
    this.mention = { open: false, start: 0, list: [], active: 0 };
    this.busy = 0;
    this.saveTimer = null;
    this.build();
    this.readState();
  }

  get promptWidget() {
    return getWidget(this.node, "prompt");
  }

  get dataWidget() {
    return getWidget(this.node, "media_data");
  }

  get modeWidget() {
    return getWidget(this.node, "mode");
  }

  /* ------------------------------------------------------- 结构 */

  build() {
    this.root.className = "pl-root";
    this.root.innerHTML = `
      <div class="pl-head">
        <span class="pl-brand">${this.profile.title}</span>
        <span class="pl-count"></span>
      </div>
      <div class="pl-modebar">
        <div class="pl-seg">
          ${MODE_ORDER.map(
            (key) => `<button type="button" data-mode="${key}">${MODE_LABELS[key]}</button>`
          ).join("")}
        </div>
        <span class="pl-backend"></span>
      </div>
      <div class="pl-msg"></div>
      <div class="pl-opts">
        <label title="视频缩放后长边的最大像素，越大越清晰也越占显存">长边上限
          <input type="number" class="pl-edge" min="256" max="4096" step="64" value="1280"></label>
        <label class="pl-keep" title="把这份素材清单追加到提示词末尾，便于模型对齐编号">
          <input type="checkbox" class="pl-legend"> 追加素材清单</label>
      </div>
      <div class="pl-sections">
        ${this.profile.kinds.map(
          (kind) => `
          <section class="pl-sec" data-kind="${kind}">
            <header class="pl-sec-head">
              <span class="pl-sec-title">${SECTION_META[kind].title}</span>
              <span class="pl-sec-count"></span>
              <span class="pl-sec-desc">${SECTION_META[kind].exts}</span>
              <span class="pl-sec-note"></span>
            </header>
            ${kind === "image" ? '<div class="pl-slots" hidden></div>' : ""}
            <div class="pl-sec-body" data-kind="${kind}"></div>
          </section>`
        ).join("")}
      </div>
      <div class="pl-note"></div>
      <div class="pl-prompt" hidden>
        <div class="pl-prompt-head"><span>提示词</span>
          <span class="pl-tip">输入 @ 引用素材，如「参考 @图1 的女孩，用 @音频1 的音色」</span>
          <span class="pl-ext" hidden>⇠ 来自外部文本节点 · 只读</span></div>
        <div class="pl-wrap">
          <textarea class="pl-ta" spellcheck="false"
            placeholder="描述画面内容，@ 可引用上方素材……"></textarea>
          <div class="pl-at" hidden></div>
        </div>
        <div class="pl-grip" title="拖动调整提示词框高度，双击复原"></div>
        <div class="pl-chips"></div>
        <div class="pl-out" hidden></div>
      </div>`;

    this.$count = this.root.querySelector(".pl-count");
    this.$backend = this.root.querySelector(".pl-backend");
    this.$msg = this.root.querySelector(".pl-msg");
    this.$edge = this.root.querySelector(".pl-edge");
    this.$legend = this.root.querySelector(".pl-legend");
    this.$sections = this.root.querySelector(".pl-sections");
    this.$ta = this.root.querySelector(".pl-ta");
    this.$at = this.root.querySelector(".pl-at");
    this.$chips = this.root.querySelector(".pl-chips");
    this.$out = this.root.querySelector(".pl-out");
    this.$tip = this.root.querySelector(".pl-tip");
    this.$ext = this.root.querySelector(".pl-ext");
    this.$prompt = this.root.querySelector(".pl-prompt");
    this.$grip = this.root.querySelector(".pl-grip");
    this.$note = this.root.querySelector(".pl-note");

    // 分区句柄
    this.$secs = {};
    this.root.querySelectorAll(".pl-sec").forEach((section) => {
      const kind = section.dataset.kind;
      this.$secs[kind] = {
        section,
        head: section.querySelector(".pl-sec-head"),
        count: section.querySelector(".pl-sec-count"),
        note: section.querySelector(".pl-sec-note"),
        body: section.querySelector(".pl-sec-body"),
        slots: section.querySelector(".pl-slots"),
        add: null,
      };
    });

    // 单库节点只显示自己那一类素材：模式栏 / 长边 / 追加清单 / 提示词 都收起来。
    // DOM 仍保留（逻辑代码到处引用它们），只是不可见、不占高度。
    if (!this.profile.mode) this.root.querySelector(".pl-modebar").hidden = true;
    if (!this.profile.edge) this.$edge.closest("label").hidden = true;
    if (!this.profile.legend) this.$legend.closest("label").hidden = true;
    if (!this.profile.edge && !this.profile.legend) this.root.querySelector(".pl-opts").hidden = true;
    if (!this.profile.prompt) {
      this.$prompt.hidden = true;
      this.$note.hidden = true;
    }

    // 每个分区自己的「＋」按钮
    for (const kind of this.profile.kinds) {
      const box = this.$secs[kind];
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pl-add";
      btn.textContent = `＋ ${KIND_LABEL[kind]}`;
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this.pickFiles(kind);
      });
      box.head.appendChild(btn);
      box.add = btn;
    }

    // 模式切换
    this.root.querySelectorAll(".pl-seg button").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this.setMode(btn.dataset.mode);
      });
    });

    this.$ta.addEventListener("input", () => {
      this.collapseDoubleSpace();
      this.writePrompt();
      this.updateMention();
    });
    this.$ta.addEventListener("click", () => this.updateMention());
    this.$ta.addEventListener("blur", () => setTimeout(() => this.closeMention(), 130));
    this.$ta.addEventListener("keydown", (e) => this.onPromptKey(e));
    this.$ta.addEventListener("keyup", (e) => {
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) this.updateMention();
    });

    // 提示词框高度：整条底边可拖，双击还原
    this.$grip.addEventListener("pointerdown", (e) => this.onGripDown(e));
    this.$grip.addEventListener("dblclick", () => this.setPromptHeight(0));

    // 连线变化时同步「提示词是不是来自外部文本节点」
    this.syncPromptSource();

    this.$sections.addEventListener("click", (e) => this.onBodyClick(e));
    this.$sections.addEventListener("input", (e) => this.onTrimInput(e));
    this.$sections.addEventListener("change", (e) => this.onTrimChange(e));
    this.$chips.addEventListener("click", (e) => {
      const chip = e.target.closest(".pl-chip");
      if (!chip) return;
      this.insertMention(chip.dataset.insert);
    });

    // 面板里的两个选项：写回原生 widget（它们才是序列化载体）
    this.$edge.addEventListener("input", () => {
      const w = getWidget(this.node, "video_max_edge");
      const v = Math.max(256, Math.min(4096, Math.round(Number(this.$edge.value) || 1280)));
      if (w) w.value = v;
      this.node.setDirtyCanvas?.(true, false);
    });
    this.$edge.addEventListener("blur", () => {
      this.$edge.value = String(getWidget(this.node, "video_max_edge")?.value ?? 1280);
    });
    this.$legend.addEventListener("change", () => {
      const w = getWidget(this.node, "append_legend");
      if (w) w.value = !!this.$legend.checked;
      this.node.setDirtyCanvas?.(true, false);
    });

    // 拖拽上传：落到哪个分区就按哪个分区收
    for (const kind of this.profile.kinds) {
      const box = this.$secs[kind];
      box.section.addEventListener("dragover", (e) => {
        e.preventDefault();
        e.stopPropagation();
        box.section.classList.add("dragover");
      });
      box.section.addEventListener("dragleave", () => box.section.classList.remove("dragover"));
      box.section.addEventListener("drop", (e) => {
        e.preventDefault();
        e.stopPropagation();
        box.section.classList.remove("dragover");
        const files = Array.from(e.dataTransfer?.files || []);
        if (files.length) this.uploadFiles(files, kind);
      });
    }
  }

  /* ------------------------------------------------------- 状态读写 */

  readState() {
    const raw = this.dataWidget?.value;
    let parsed = [];
    try {
      const data = typeof raw === "string" ? JSON.parse(raw || "[]") : raw;
      parsed = Array.isArray(data) ? data : data?.items || [];
    } catch {
      parsed = [];
    }
    this.items = parsed
      .filter((it) => it && it.file && it.kind)
      // 单库节点只留本类素材：否则从旧素材库复制粘贴过来时，图片库里会混进音频条目
      .filter((it) => this.profile.kinds.includes(it.kind))
      .map((it) => ({
        id: it.id || makeId(),
        kind: it.kind,
        file: it.file,
        name: it.name || String(it.file).split("/").pop(),
        duration: Number(it.duration) || 0,
        start: Number(it.start) || 0,
        end: Number(it.end) || Number(it.duration) || 0,
        keepAudio: it.keepAudio !== false,
        hasAudio: !!it.hasAudio,
        // 图生模式用："" = 没指定，自动按顺序挑；"first"/"last" = 手工指定的首帧/尾帧
        role: it.role === "first" || it.role === "last" ? it.role : "",
        width: Number(it.width) || 0,
        height: Number(it.height) || 0,
      }));

    const label = String(this.modeWidget?.value ?? "");
    // 存的可能是中文标签、内部 key，或旧版的合并模式 —— MODE_BY_LABEL 都兜住了
    this.mode = MODE_BY_LABEL[label] || (MODE_LABELS[label] ? label : MODE_REFERENCE);

    if (this.promptWidget) this.$ta.value = this.promptWidget.value || "";
    if (this.$edge) this.$edge.value = String(getWidget(this.node, "video_max_edge")?.value ?? 1280);
    if (this.$legend) this.$legend.checked = !!getWidget(this.node, "append_legend")?.value;

    // 上次拖出来的提示词框高度
    this.setPromptHeight(Number(this.node.properties?.[PROMPT_H_KEY]) || 0, { save: false });

    this.syncLegacyPrompt();
    this.syncPromptSource();
    this.render();
  }

  /**
   * 提示词已经拆到「🦁 提示词」节点，这里默认不显示。
   * 只有旧工作流的 prompt widget 里还留着内容时才把那一块露出来（内容仍然生效），
   * 免得用户升级后发现提示词「不见了」又找不到在哪儿改。
   */
  syncLegacyPrompt() {
    // 单库节点没有提示词区（提示词在「🦁 提示词」节点里），这里直接收起来
    if (!this.profile.prompt) {
      this.$prompt.hidden = true;
      this.$note.hidden = true;
      return;
    }
    const legacy = String(this.promptWidget?.value || "").trim();
    this.$prompt.hidden = !legacy;
    this.$note.classList.toggle("warn", !!legacy);
    this.$note.textContent = legacy
      ? "⚠ 这段是旧版内联提示词，仍然生效。建议改用独立的「🦁 提示词」节点：拉得更开，@ 菜单还带缩略图。"
      : "提示词用「🦁 提示词」节点写：把本节点的 🗂️素材库 接到它的 media 输入口，@图1 之类才有编号。";
    this.syncPanel();
  }

  save() {
    // 立即写进 widget，保证立刻保存工作流也不会丢数据；只把重绘做节流
    if (this.dataWidget) this.dataWidget.value = JSON.stringify({ version: 1, items: this.items });
    clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => this.node.setDirtyCanvas?.(true, false), 90);
  }

  saveMode() {
    const widget = this.modeWidget;
    if (widget) widget.value = MODE_LABELS[this.mode];
    this.node.setDirtyCanvas?.(true, false);
  }

  writePrompt() {
    if (this.promptWidget) this.promptWidget.value = this.$ta.value;
    this.node.setDirtyCanvas?.(true, false);
  }

  setMode(mode) {
    if (!MODE_LABELS[mode] || mode === this.mode) return;
    this.mode = mode;
    this.saveMode();

    const blocked = isKeyframeMode(mode)
      ? this.items.filter((it) => it.kind !== "image").length
      : 0;
    this.render();
    this.syncPanel();
    if (blocked) {
      this.notify(`已切到「${MODE_LABELS[mode]}」：${blocked} 个视频/音频素材暂时不参与，切回来即可恢复`, "ok");
    }
  }

  /* ------------------------------------------------------- 提示词框高度 */

  /**
   * 拖动底边把手改高度。
   * 不用 textarea 自带的 resize:vertical，原因是：浏览器只在右下角留十几个像素的
   * 命中区，很难抓；而且 DOM 面板的高度被 computeSize 写死，拖大之后多出来的部分
   * 会被 .pl-root 的 overflow:hidden 裁掉，表现为「拖了像是没反应」。
   */
  onGripDown(event) {
    event.preventDefault();
    event.stopPropagation();
    const startY = event.clientY;
    const startH = this.$ta.offsetHeight || PROMPT_H_MIN;
    this.$grip.classList.add("on");

    const onMove = (ev) => {
      this.setPromptHeight(startH + (ev.clientY - startY), { save: false });
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      this.$grip.classList.remove("on");
      this.setPromptHeight(this.$ta.offsetHeight); // 松手才写进 properties
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  /** height 传 0 表示还原成 CSS 默认高度。 */
  setPromptHeight(height, opts = {}) {
    const want = Number(height) || 0;
    this.$ta.style.height = want > 0 ? `${clamp(want, PROMPT_H_MIN, PROMPT_H_MAX)}px` : "";
    if (opts.save !== false) {
      // 存进 node.properties 跟着工作流走，重新打开还是这个高度
      this.node.properties = this.node.properties || {};
      this.node.properties[PROMPT_H_KEY] = want > 0 ? Math.round(this.$ta.offsetHeight) : 0;
    }
    this.syncPanel();
  }

  /** 提示词区比默认状态多占的高度（0 表示没动过）。 */
  promptExtra() {
    // CSS 里 .pl-ta 的 min-height 就是 PROMPT_H_MIN，空的时候 offsetHeight 正好等于它
    return Math.max(0, (this.$ta?.offsetHeight || PROMPT_H_MIN) - PROMPT_H_MIN);
  }

  /**
   * DOM 面板在节点里的纵向起点，也就是「标题栏 + 输入插槽」那一段。
   * 接了 vae 之类的线、或者多了 prompt_text 这种纯 socket 插槽，这一段都会变，
   * 所以不能写死 46，取 DOM widget 布局后的 last_y 最准（还没布局时退回 46 兜底）。
   */
  chrome() {
    const y = getWidget(this.node, UI_WIDGET)?.last_y;
    return Number.isFinite(y) && y > 0 ? y + 6 : 46;
  }

  /**
   * 面板高度 = 节点剩余空间，跟着节点一起长。
   *
   * 以前是「_uiHeight 写死 500、节点按内容撑」—— 用户把节点拖大时外框变大、面板不变，
   * 底下留一大块空白（截图里红圈那位置）。现在反过来：
   *   · 节点被拖大 → 面板铺满，内部靠 flex/grid 重排（分区变高、缩略图变宽）
   *   · 节点被拖小到装不下内容 → 只把节点撑回「标题栏 + 内容最小高度」，不让内容被裁
   *
   * `_minPanel` 是内容最小高度（给 `getMinHeight` 用），`_uiHeight` 是当前实际高度。
   * 两个必须分开：getMinHeight 返回实际高度的话，节点就再也拖不小了。
   */
  syncPanel() {
    const node = this.node;
    const chrome = this.chrome();
    // 图生视频 / 首尾帧：顶部多出一排固定槽位（196 / 图生视频 300，含间距），面板最小高度跟着加，
    // 不然槽位会把下面的图片池挤到没有空间
    const slotExtra = isKeyframeMode(this.mode) && this.profile.kinds.includes("image")
      ? (this.mode === MODE_I2V ? SLOTS_H_I2V : SLOTS_H)
      : 0;
    const minPanel = Math.round(this.profile.height + this.promptExtra() + slotExtra);
    this._minPanel = minPanel;

    const width = node.size?.[0] || 520;
    const total = node.size?.[1] || 0;
    if (total + 0.5 < chrome + minPanel) {
      node.setSize([width, chrome + minPanel]);
      node.setDirtyCanvas?.(true, false);
    }

    const room = Math.max(
      this.profile.height + slotExtra,
      Math.round((node.size?.[1] || 0) - chrome - 8)
    );
    if (room !== this._uiHeight) {
      this._uiHeight = room;
      // 兜底：框架这一帧没重排 DOM widget 时，先自己把高度铺满
      if (this.root) this.root.style.height = `${room}px`;
      node.setDirtyCanvas?.(true, false);
    }
  }

  /* ------------------------------------------------------- 外部文本节点 */

  /** prompt_text 是 force_input 的纯 socket：只有 input 没有 widget，靠 link 判断接线。 */
  get promptInput() {
    return this.node.inputs?.find((input) => input.name === "prompt_text") || null;
  }

  isPromptExternal() {
    // 断线时 link 是 null（老版本也可能是 -1），不要用 !!link 判，
    // 因为极少数情况下 link id 会从 0 开始。
    const link = this.promptInput?.link;
    return link !== null && link !== undefined && link !== -1;
  }

  /** 接线状态变了就切只读态 + 换头部提示（连线 / 断线都由 onConnectionsChange 触发）。 */
  syncPromptSource() {
    const external = this.isPromptExternal();
    if (this.$ta.readOnly !== external) this.$ta.readOnly = external;
    if (external) this.closeMention();
    this.$ext.hidden = !external;
    // 接了外部节点时只留橙色来源标记，@ 提示交给外面的节点，避免两段文字挤一行
    if (this.$tip) this.$tip.hidden = external;
    this.$ta.placeholder = external ? "（内容由外部文本节点提供）" : "描述画面内容，@ 可引用上方素材……";
    this.$ta.title = external ? "接了外部文本节点，输入框只读" : "";
    this.syncPanel();
  }

  /* ------------------------------------------------------- 编号（与后端一致） */

  /**
   * 挑首尾帧，规则必须和后端 `prompt_compile.pick_keyframes()` 一字不差：
   * 先看 `item.role`（"first" / "last"）；一张都没手工标过，才回落成「第 1 张首帧、第 2 张尾帧」。
   * 只标尾帧是允许的（只收束结尾，不指定开头），这时 first 为 null。
   * 图生视频只有一个槽位：只取首帧，尾帧恒为 null。
   */
  pickKeyframes() {
    const images = this.items.filter((i) => i.kind === "image");
    const first = images.find((i) => i.role === "first") || null;
    const last = images.find((i) => i.role === "last") || null;
    if (this.mode === MODE_I2V) return { first: first || images[0] || null, last: null, auto: !first };
    if (first || last) return { first, last, auto: false };
    return { first: images[0] || null, last: images[1] || null, auto: true };
  }

  /** 图生视频 / 首尾帧：按槽位挑图，给 role 不给 tag；参考模式：三类各自编号。 */
  tags() {
    const map = new Map();
    const images = this.items.filter((i) => i.kind === "image");

    if (isKeyframeMode(this.mode)) {
      const { first, last, auto } = this.pickKeyframes();
      const picked = [first, last].filter(Boolean);
      picked.forEach((it, i) => {
        map.set(it.id, {
          short: `@图${i + 1}`,
          role: it === first ? "首帧" : "尾帧",
          autoRole: auto,
          tag: "",
          noTag: true,
        });
      });
      // 没进首尾帧的图：还能点角标改角色，别把入口藏起来
      images
        .filter((it) => !picked.some((p) => p.id === it.id))
        .forEach((it) => map.set(it.id, { short: "", tag: "", noTag: true, over: true, unset: true }));
      // 视频 / 音频在图生模式下不编号，但仍然让 chip 认得出（点了会提示不可用）
      this.items
        .filter((i) => i.kind !== "image")
        .forEach((it) => map.set(it.id, { short: "", tag: "", noTag: true, unused: true }));
      return map;
    }

    const videos = this.items.filter((i) => i.kind === "video");
    const audios = this.items.filter((i) => i.kind === "audio");
    let audio = 0;
    images.forEach((it, i) => map.set(it.id, { tag: `<Picture ${i + 1}>`, short: `@图${i + 1}` }));
    videos.forEach((it, i) => {
      const entry = { tag: `<Video ${i + 1}>`, short: `@视频${i + 1}` };
      if (it.keepAudio && it.hasAudio) {
        audio += 1;
        entry.audioTag = `<Audio ${audio}>`;
        entry.audioShort = `@视频${i + 1}原声`;
      }
      map.set(it.id, entry);
    });
    audios.forEach((it) => {
      audio += 1;
      map.set(it.id, { tag: `<Audio ${audio}>`, short: `@音频${audio}`, isAudio: true });
    });
    return map;
  }

  usableImageCount() {
    if (isKeyframeMode(this.mode)) {
      const { first, last } = this.pickKeyframes();
      return (first ? 1 : 0) + (last ? 1 : 0);
    }
    return this.items.filter((i) => i.kind === "image").length;
  }

  /* ------------------------------------------------------- 渲染 */

  render() {
    const map = this.tags();
    this.map = map;
    const counts = { image: 0, video: 0, audio: 0 };
    this.items.forEach((it) => (counts[it.kind] += 1));

    // 顶栏总览
    const parts = [];
    if (counts.image) parts.push(`${counts.image} 图`);
    if (counts.audio) parts.push(`${counts.audio} 音频`);
    if (counts.video) parts.push(`${counts.video} 视频`);
    this.$count.textContent = parts.length ? parts.join(" · ") : "还没有素材";

    // 模式按钮 + 后端提示
    this.root.querySelectorAll(".pl-seg button").forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.mode === this.mode);
    });
    this.$backend.textContent = `→ ${MODE_BACKEND[this.mode]}`;

    const keyframeMode = isKeyframeMode(this.mode);
    const i2vMode = this.mode === MODE_I2V;

    for (const kind of this.profile.kinds) {
      const box = this.$secs[kind];
      const off = keyframeMode && kind !== "image";
      const limit = kind === "image" && keyframeMode
        ? (i2vMode ? 1 : MAX_KEYFRAMES)
        : SECTION_META[kind].limit;

      box.section.classList.toggle("off", off);
      box.count.textContent =
        kind === "image" && keyframeMode
          ? `${counts[kind]} 张 · ${this.usableImageCount()} 参与`
          : `${counts[kind]} / ${limit}`;
      box.note.textContent = kind === "image" && keyframeMode
        ? (i2vMode ? "拖一张图到「首帧」槽位" : "拖图到首帧 / 尾帧槽位即可替换")
        : "";
      box.add.hidden = off;
      if (off) {
        let tag = box.head.querySelector(".pl-off-tag");
        if (!tag) {
          tag = document.createElement("span");
          tag.className = "pl-off-tag";
          tag.textContent = "此模式不参与";
          box.head.appendChild(tag);
        }
      } else {
        box.head.querySelector(".pl-off-tag")?.remove();
      }

      // 图生视频 / 首尾帧：顶部先铺固定槽位（1 个或 2 个），下面才是可拖的图片池
      if (kind === "image" && box.slots) {
        this.renderSlots(box.slots, keyframeMode, i2vMode, map);
      }

      box.body.innerHTML = "";
      const list = this.items.filter((it) => it.kind === kind);
      if (!list.length) {
        box.body.appendChild(this.emptyState(kind));
      } else if (kind === "image") {
        list.forEach((item, index) =>
          box.body.appendChild(this.imageCard(item, map.get(item.id), index))
        );
      } else {
        list.forEach((item) => box.body.appendChild(this.mediaCard(item, map.get(item.id))));
      }
    }

    // 素材标签 chips
    this.$chips.innerHTML = "";
    for (const item of this.items) {
      const entry = map.get(item.id);
      if (!entry || !entry.short) continue;
      const chip = document.createElement("span");
      chip.className = entry.noTag ? "pl-chip plain" : "pl-chip";
      chip.dataset.insert = entry.short;
      chip.title = entry.noTag
        ? `插入 ${entry.short}（${entry.role || "本模式不参与"}）`
        : `插入 ${entry.short} → ${entry.tag}`;
      chip.innerHTML = entry.noTag
        ? `${esc(entry.short)}<em>${esc(entry.role || "不参与")}</em>`
        : `${esc(entry.short)}<em>${esc(entry.tag)}</em>`;
      this.$chips.appendChild(chip);
      if (entry.audioShort) {
        const second = document.createElement("span");
        second.className = "pl-chip";
        second.dataset.insert = entry.audioShort;
        second.title = `插入 ${entry.audioShort} → ${entry.audioTag}`;
        second.innerHTML = `${esc(entry.audioShort)}<em>${esc(entry.audioTag)}</em>`;
        this.$chips.appendChild(second);
      }
    }
  }

  /**
   * 图生视频 / 首尾帧的固定槽位：图生视频 1 个（首帧），首尾帧 2 个（首帧 + 尾帧）。
   * 槽位是拖放目标 —— 把下面图片池里的任意一张拖上来就替换；点空槽可以直接选文件。
   */
  renderSlots(el, keyframeMode, i2vMode, map) {
    if (!keyframeMode) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.hidden = false;
    el.dataset.count = i2vMode ? "1" : "2";

    const { first, last } = this.pickKeyframes();
    const slots = i2vMode
      ? [{ role: "first", label: "首帧", item: first }]
      : [
          { role: "first", label: "首帧", item: first },
          { role: "last", label: "尾帧", item: last },
        ];

    el.innerHTML = slots
      .map((slot) => {
        const it = slot.item;
        const thumb = it
          ? `<img src="${thumbUrl(it)}" alt="" loading="lazy">`
          : `<div class="pl-slot-ph">＋</div>`;
        return `
        <div class="pl-slot${it ? "" : " empty"}" data-slot="${slot.role}"
             title="${it ? `${esc(it.name)} —— 拖别的图进来即可替换` : "拖一张图进来，或点这里选图"}">
          <span class="pl-slot-label">${slot.label}</span>
          ${it ? '<span class="pl-slot-del" title="清空这个槽位">×</span>' : ""}
          <div class="pl-slot-thumb">${thumb}</div>
          <div class="pl-slot-name">${it ? esc(it.name) : "拖图到这里"}</div>
        </div>`;
      })
      .join("");

    el.querySelectorAll(".pl-slot").forEach((node) => {
      const role = node.dataset.slot;
      node.addEventListener("click", (e) => {
        // 刚把图拖进槽位时浏览器还会补一个 click，别让它再弹出选文件框
        if (this.recentDrag()) return;
        if (e.target.closest(".pl-slot-del")) {
          this.assignRole("", role);
          return;
        }
        if (!node.classList.contains("empty")) return;
        this.pickFiles("image", role);
      });
      // 外部文件直接拖到槽位：按槽位角色收（先把文件存进来，再指定角色）
      node.addEventListener("dragover", (e) => {
        if (!e.dataTransfer?.types?.includes("Files")) return;
        e.preventDefault();
        e.stopPropagation();
        node.classList.add("over");
      });
      node.addEventListener("dragleave", () => node.classList.remove("over"));
      node.addEventListener("drop", (e) => {
        const files = Array.from(e.dataTransfer?.files || []);
        if (!files.length) return;
        e.preventDefault();
        e.stopPropagation();
        node.classList.remove("over");
        this.pendingRole = role || "";
        this.uploadFiles(files, "image");
      });
    });
  }

  /** 拖拽结束后的极短窗口内忽略 click，避免「放下图」被当成「点卡片插引用 / 点空槽选文件」 */
  recentDrag() {
    return Date.now() - (this._dragEndAt || 0) < 350;
  }

  /** 指针位置下面是哪个槽位（幽灵层 setPointerCapture 后 elementFromPoint 仍能命中） */
  slotAt(x, y) {
    const el = document.elementFromPoint(x, y);
    return el?.closest?.(".pl-slot") || null;
  }

  highlightSlot(target) {
    this.root.querySelectorAll(".pl-slot.over").forEach((n) => {
      if (n !== target) n.classList.remove("over");
    });
    target?.classList.add("over");
  }

  /**
   * 卡片按下后开始拖拽：> 8px 才算拖（否则还是点击插引用）。
   * 不用 HTML5 dataTransfer —— DOM widget 里的原生拖拽会被画布吞掉，pointer 事件更稳。
   */
  beginSlotDrag(e, item) {
    if (e.button !== 0 || !isKeyframeMode(this.mode) || item.kind !== "image") return;
    if (e.target.closest(".pl-del") || e.target.closest(".pl-role[data-role]")) return;

    const startX = e.clientX;
    const startY = e.clientY;
    let active = false;
    let ghost = null;

    const onMove = (ev) => {
      if (!active) {
        if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < 8) return;
        active = true;
        ghost = document.createElement("div");
        ghost.className = "pl-ghost";
        ghost.innerHTML = `<img src="${thumbUrl(item)}" alt="">`;
        document.body.appendChild(ghost);
      }
      ghost.style.left = `${ev.clientX}px`;
      ghost.style.top = `${ev.clientY}px`;
      this.highlightSlot(this.slotAt(ev.clientX, ev.clientY));
      ev.preventDefault();
    };

    const finish = (ev, dropped) => {
      window.removeEventListener("pointermove", onMove, true);
      window.removeEventListener("pointerup", onUp, true);
      window.removeEventListener("pointercancel", onCancel, true);
      if (!active) return; // 没拖动，交给 click 处理
      ghost?.remove();
      ghost = null;
      this.highlightSlot(null);
      this._dragEndAt = Date.now();
      if (!dropped) return;
      const slot = this.slotAt(ev.clientX, ev.clientY);
      if (slot) this.assignRole(item.id, slot.dataset.slot);
    };

    const onUp = (ev) => finish(ev, true);
    const onCancel = (ev) => finish(ev, false);

    window.addEventListener("pointermove", onMove, true);
    window.addEventListener("pointerup", onUp, true);
    window.addEventListener("pointercancel", onCancel, true);
  }

  /** 把某张图放进槽位：同角色的其它图先清掉，一张图不会同时占首帧和尾帧。 */
  assignRole(id, role) {
    if (!role) return;
    for (const it of this.items) {
      if (it.role === role && it.id !== id) it.role = "";
    }
    const item = this.items.find((i) => i.id === id);
    if (item && item.kind === "image") item.role = role;
    this.save();
    this.render();
  }

  emptyState(kind) {
    const el = document.createElement("div");
    el.className = "pl-empty-sm";
    el.textContent =
      kind === "image"
        ? "拖入图片，或点「＋ 图片」"
        : kind === "audio"
        ? "拖入音频，或点「＋ 音频」"
        : "拖入视频，或点「＋ 视频」";
    return el;
  }

  /** 图片：方形缩略图 + @图N / 首帧·尾帧 角标（图生视频 / 首尾帧下可拖进槽位） */
  imageCard(item, entry, index) {
    const el = document.createElement("div");
    el.className = "pl-img";
    el.dataset.id = item.id;
    el.title = `${item.name}${item.width ? `\n${item.width}×${item.height}` : ""}\n点击插入引用`;
    if (entry?.over) el.classList.add("dim");

    const badge = entry?.short ? `<span class="pl-badge">${esc(entry.short)}</span>` : "";
    // 图生视频 / 首尾帧才有槽位概念：角标显示角色，点一下仍然可以循环切换
    let role = "";
    if (isKeyframeMode(this.mode)) {
      const tone = entry?.role === "尾帧" ? " last" : "";
      // auto = 没手工指定、按顺序自动挑的；none = 这张没参与
      const kind = entry?.role ? (entry.autoRole ? " auto" : "") : " none";
      // 没进槽位的只显示「＋」，悬停才由 CSS 展开「首/尾」
      const label = entry?.role ? esc(entry.role) : "＋<i>首/尾</i>";
      const tip = entry?.role
        ? `${entry.autoRole ? "自动挑的" : "已指定"}${entry.role}，也可以直接把这张图拖到上方槽位`
        : "拖到上方的首帧 / 尾帧槽位，或点一下指定";
      role = `<span class="pl-role${tone}${kind}" data-role="1" title="${tip}">${label}</span>`;
    }

    el.innerHTML = `
      <div class="pl-img-thumb">
        <img src="${thumbUrl(item)}" alt="" loading="lazy">
        ${badge}
        <span class="pl-del" title="移除">×</span>
        ${role}
      </div>
      <div class="pl-img-name">${esc(item.name)}</div>`;

    const img = el.querySelector("img");
    img?.addEventListener("error", () => {
      const holder = el.querySelector(".pl-img-thumb");
      if (holder) {
        const ph = document.createElement("div");
        ph.className = "pl-ph";
        ph.textContent = "🖼";
        holder.insertBefore(ph, holder.firstChild);
        img.remove();
      }
    });

    // 图生视频 / 首尾帧：整张卡可拖到上方槽位替换（用 pointer 事件自己实现，见 beginSlotDrag）
    if (isKeyframeMode(this.mode)) {
      el.dataset.drag = "1";
      el.addEventListener("pointerdown", (e) => this.beginSlotDrag(e, item));
      // 压掉浏览器原生拖拽，免得拖动时拖出系统里那张半透明图片
      el.addEventListener("dragstart", (e) => e.preventDefault());
    }
    return el;
  }

  /** 音频 / 视频：横排卡片 + 可展开的裁剪面板 */
  mediaCard(item, entry) {
    const el = document.createElement("div");
    el.className = "pl-card";
    el.dataset.id = item.id;

    const isTrimable = item.kind !== "image";
    const meta = [];
    meta.push(`共 ${fmt(item.duration)}`);
    meta.push(`用 ${fmt(Math.max(0, item.end - item.start))}`);
    if (item.kind === "video" && !item.hasAudio) meta.push("无音轨");

    const thumb =
      item.kind === "audio"
        ? `<div class="pl-ph">🎵</div>`
        : `<img src="${thumbUrl(item)}" alt="" loading="lazy">`;

    el.innerHTML = `
      <div class="pl-thumb">${thumb}</div>
      <div class="pl-info">
        <div class="pl-name" title="${esc(item.name)}">${esc(item.name)}</div>
        <div class="pl-sub">
          ${entry?.short ? `<span class="pl-tag">${esc(entry.short)}</span>` : ""}
          ${meta.map((m) => `<span>${esc(m)}</span>`).join("")}
        </div>
      </div>
      <div class="pl-ops">
        ${isTrimable ? `<button data-act="trim" title="裁剪时长">✂ 裁剪</button>` : ""}
        <button data-act="del" title="移除">✕</button>
      </div>`;

    if (isTrimable && this.expanded.has(item.id)) {
      el.appendChild(this.trimPanel(item));
    }

    const img = el.querySelector(".pl-thumb img");
    if (img) {
      img.addEventListener("error", () => {
        const holder = el.querySelector(".pl-thumb");
        if (holder) holder.innerHTML = `<div class="pl-ph">${item.kind === "video" ? "🎬" : "🖼"}</div>`;
      });
    }
    return el;
  }

  trimPanel(item) {
    const wrap = document.createElement("div");
    wrap.className = "pl-trim";
    const dur = Math.max(0.1, item.duration || MAX_SECONDS);
    const start = clamp(item.start, 0, Math.max(0, dur - 0.05));
    const end = clamp(item.end, start + 0.05, dur);
    const keep = item.keepAudio && item.hasAudio;

    wrap.innerHTML = `
      <div class="pl-railwrap">
        <div class="pl-rail"></div>
        <div class="pl-fill"></div>
        <input type="range" class="pl-rs" min="0" max="${dur}" step="0.05" value="${start}">
        <input type="range" class="pl-re" min="0" max="${dur}" step="0.05" value="${end}">
      </div>
      <div class="pl-nums">
        <label>起点 <input type="number" class="pl-ns" min="0" max="${dur}" step="0.05" value="${start.toFixed(2)}"></label>
        <label>终点 <input type="number" class="pl-ne" min="0" max="${dur}" step="0.05" value="${end.toFixed(2)}"></label>
        <span class="pl-len">时长 ${fmt(end - start)}</span>
        ${
          end - start > MAX_SECONDS
            ? `<span style="color:#c0392b">超过 ${MAX_SECONDS}s，将被截断</span>`
            : ""
        }
      </div>
      ${
        item.kind === "video" && item.hasAudio
          ? `<label class="pl-keep"><input type="checkbox" class="pl-ka" ${keep ? "checked" : ""}>
               保留原声（单独作 &lt;Audio&gt; 参考）</label>`
          : ""
      }
      <div class="pl-quick">
        <button data-act="full">全选</button>
        <button data-act="first5">取前 ${Math.min(MAX_SECONDS, Math.max(0.3, item.duration || MAX_SECONDS)).toFixed(item.duration && item.duration < 10 ? 1 : 0)}s</button>
        <button data-act="half">取前一半</button>
      </div>`;

    this.paintRail(wrap, item);
    return wrap;
  }

  paintRail(wrap, item) {
    const dur = Math.max(0.1, item.duration || MAX_SECONDS);
    const fill = wrap.querySelector(".pl-fill");
    if (fill) {
      fill.style.left = `${(clamp(item.start, 0, dur) / dur) * 100}%`;
      fill.style.width = `${(Math.max(0, clamp(item.end, 0, dur) - clamp(item.start, 0, dur)) / dur) * 100}%`;
    }
  }

  /* ------------------------------------------------------- 列表交互 */

  onBodyClick(event) {
    // 图片卡：删除 / 插入引用
    const imgCard = event.target.closest(".pl-img");
    if (imgCard) {
      event.stopPropagation();
      // 刚拖拽放下（或拖拽取消）时忽略这次 click：不要顺手插一个 @图N
      if (this.recentDrag()) return;
      const item = this.items.find((i) => i.id === imgCard.dataset.id);
      if (!item) return;
      if (event.target.closest(".pl-del")) {
        this.removeItem(item);
        return;
      }
      // 缩略图左上角那个「首帧 / 尾帧 / ＋」本身就是切换按钮，别当成插引用
      if (event.target.closest(".pl-role[data-role]")) {
        this.cycleRole(item);
        return;
      }
      const entry = this.map?.get(item.id);
      if (!entry?.short) {
        this.notify(
          entry?.unset
            ? `${MODE_LABELS[this.mode]}模式只认${this.mode === MODE_I2V ? "一张图" : "两张图"}：把这张拖到上方槽位，或点角标指定角色`
            : `${MODE_LABELS[this.mode]}模式只用图片，${KIND_LABEL[item.kind] || "这类素材"}切到「参考生视频」才参与`,
          "err"
        );
        return;
      }
      this.insertMention(entry.short);
      return;
    }

    // 音频 / 视频卡
    const btn = event.target.closest("button[data-act]");
    if (!btn) return;
    event.stopPropagation();
    const card = btn.closest(".pl-card");
    if (!card) return;
    const item = this.items.find((i) => i.id === card.dataset.id);
    if (!item) return;
    const act = btn.dataset.act;

    if (act === "del") {
      this.removeItem(item);
      return;
    }
    if (act === "trim") {
      if (this.expanded.has(item.id)) this.expanded.delete(item.id);
      else this.expanded.add(item.id);
      this.render();
      return;
    }
    if (act === "full") {
      item.start = 0;
      item.end = item.duration || MAX_SECONDS;
    } else if (act === "first5") {
      item.start = 0;
      item.end = Math.min(item.duration || MAX_SECONDS, MAX_SECONDS);
    } else if (act === "half") {
      const half = Math.max(0.2, (item.duration || MAX_SECONDS) / 2);
      item.start = 0;
      item.end = Math.min(item.duration || half, half);
    }
    this.refreshCard(card, item);
    this.save();
  }

  removeItem(item) {
    this.items = this.items.filter((i) => i.id !== item.id);
    this.expanded.delete(item.id);
    this.save();
    this.render();
  }

  /**
   * 点缩略图左上角的角标循环：图生视频 无 → 首帧 → 无；首尾帧 无 → 首帧 → 尾帧 → 无。
   * 「首帧」「尾帧」各自最多一个，设成哪个就把别的同类清掉 —— 后端只认第一张，
   * 前端不互斥的话会出现「两张都显示首帧、实际只用其中一张」的错觉。
   */
  cycleRole(item) {
    // 还没人手工标过时，先把「自动挑的第 1/2 张」落成显式角色：
    // 否则一改某张，另一张的自动角色就跟着失效，看着像凭空丢了尾帧
    if (this.pickKeyframes().auto) {
      const { first, last } = this.pickKeyframes();
      if (first) first.role = "first";
      if (last) last.role = "last";
    }

    const order = this.mode === MODE_I2V ? ["", "first"] : ["", "first", "last"];
    const next = order[(order.indexOf(item.role || "") + 1) % order.length];
    if (next) {
      for (const other of this.items) {
        if (other.id !== item.id && other.role === next) other.role = "";
      }
    }
    item.role = next;
    this.save();
    this.render();
    this.notify(
      next === "first" ? "设为首帧" : next === "last" ? "设为尾帧" : "取消首尾帧，这张不参与",
      "ok"
    );
  }

  onTrimInput(event) {
    const input = event.target;
    const card = input.closest(".pl-card");
    if (!card) return;
    event.stopPropagation();
    const item = this.items.find((i) => i.id === card.dataset.id);
    if (!item) return;
    const dur = Math.max(0.1, item.duration || MAX_SECONDS);

    if (input.classList.contains("pl-rs")) {
      item.start = clamp(Math.min(Number(input.value), item.end - 0.05), 0, dur);
    } else if (input.classList.contains("pl-re")) {
      item.end = clamp(Math.max(Number(input.value), item.start + 0.05), 0.05, dur);
    } else if (input.classList.contains("pl-ns")) {
      item.start = clamp(Math.min(Number(input.value), item.end - 0.05), 0, dur);
    } else if (input.classList.contains("pl-ne")) {
      item.end = clamp(Math.max(Number(input.value), item.start + 0.05), 0.05, dur);
    } else if (input.classList.contains("pl-ka")) {
      item.keepAudio = input.checked;
      this.render();
      this.save();
      return;
    } else {
      return;
    }
    this.refreshCard(card, item);
    this.save();
  }

  onTrimChange(event) {
    const input = event.target;
    const card = input.closest(".pl-card");
    if (!card || !input.classList.contains("pl-rs")) return;
    const item = this.items.find((i) => i.id === card.dataset.id);
    const img = card.querySelector(".pl-thumb img");
    if (item && img) img.src = thumbUrl(item);
  }

  /** 局部刷新裁剪区，避免整表重绘导致滑块拖拽丢失焦点 */
  refreshCard(card, item) {
    const wrap = card.querySelector(".pl-trim");
    if (!wrap) return;
    const set = (sel, value) => {
      const el = wrap.querySelector(sel);
      if (el && document.activeElement !== el) el.value = value;
    };
    set(".pl-rs", item.start.toFixed(2));
    set(".pl-re", item.end.toFixed(2));
    set(".pl-ns", item.start.toFixed(2));
    set(".pl-ne", item.end.toFixed(2));
    this.paintRail(wrap, item);

    const len = wrap.querySelector(".pl-len");
    const length = item.end - item.start;
    if (len) {
      len.textContent = `时长 ${fmt(length)}`;
      len.style.color = length > MAX_SECONDS ? "#c0392b" : "#4a90e2";
    }

    // 卡片副标题里的"用 xx"
    const sub = card.querySelector(".pl-sub");
    if (sub) {
      const spans = sub.querySelectorAll("span:not(.pl-tag)");
      if (spans.length >= 2) spans[spans.length - 1].textContent = `用 ${fmt(length)}`;
    }
  }

  /* ------------------------------------------------------- 上传 */

  /** role 有值时，上传完成后自动把新图放进那个槽位（点空槽位选图就走这条路）。 */
  pickFiles(kind, role = "") {
    const input = document.createElement("input");
    input.type = "file";
    input.multiple = !role;
    input.accept = KIND_EXTS[kind].map((e) => `.${e}`).join(",");
    input.onchange = () => {
      const files = Array.from(input.files || []);
      if (!files.length) return;
      this.pendingRole = role || "";
      this.uploadFiles(files, kind);
    };
    input.click();
  }

  async uploadFiles(files, expected = null) {
    for (const file of files) {
      const kind = kindFromName(file.name);
      if (!kind) {
        this.notify(`不支持的格式：${file.name}`, "err");
        continue;
      }
      if (expected && kind !== expected) {
        this.notify(`${file.name} 是${KIND_LABEL[kind]}，不能放进「${KIND_LABEL[expected]}」区`, "err");
        continue;
      }
      this.setBusy(1);
      try {
        const form = new FormData();
        form.append("file", file);
        form.append("kind", kind);
        const response = await api.fetchApi("/pixlion/media/upload", { method: "POST", body: form });
        if (response.status === 404 || response.status === 405) {
          throw new Error("上传接口尚未就绪 —— 它是随 ComfyUI 启动时挂载的，热重载不会补挂。请重启 ComfyUI 后再试。");
        }
        const data = await response.json().catch(() => ({}));
        if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);
        this.addItem(data);
        this.notify(`已添加 ${data.name}`, "ok");
      } catch (error) {
        this.notify(`上传失败：${error.message}`, "err");
      } finally {
        this.setBusy(-1);
      }
    }
  }

  addItem(data) {
    const duration = Number(data.duration) || 0;
    const item = {
      id: makeId(),
      kind: data.kind,
      file: data.file,
      name: data.name,
      duration,
      start: 0,
      end: duration || 0,
      keepAudio: !!data.has_audio,
      hasAudio: !!data.has_audio,
      role: "",
      width: Number(data.width) || 0,
      height: Number(data.height) || 0,
    };
    this.items.push(item);
    // 从槽位里点「＋」选的图，上传完直接占住那个槽位
    if (this.pendingRole && item.kind === "image") {
      for (const other of this.items) {
        if (other.role === this.pendingRole) other.role = "";
      }
      item.role = this.pendingRole;
    }
    this.pendingRole = "";
    // 新素材默认展开视频/音频的裁剪面板，方便立刻修
    if (item.kind !== "image") this.expanded.add(item.id);
    this.save();
    this.render();
  }

  setBusy(delta) {
    this.busy = Math.max(0, this.busy + delta);
    this.root.querySelectorAll(".pl-add").forEach((b) => (b.disabled = this.busy > 0));
  }

  notify(text, type = "") {
    this.$msg.textContent = text;
    this.$msg.className = `pl-msg show ${type}`;
    clearTimeout(this.msgTimer);
    this.msgTimer = setTimeout(() => {
      this.$msg.className = "pl-msg";
    }, 3000);
  }

  /* ------------------------------------------------------- @ 引用 */

  mentionEntries() {
    const map = this.tags();
    const list = [];
    for (const item of this.items) {
      const entry = map.get(item.id);
      if (!entry?.short) continue;
      const note = entry.noTag
        ? `（${entry.role || "本模式不参与"}，不产生标签）`
        : `→ ${entry.tag}`;
      list.push({
        insert: entry.short,
        tag: entry.tag || entry.role || "不参与",
        name: `${item.name} ${note}`,
        kind: item.kind,
      });
      if (entry.audioShort) {
        list.push({ insert: entry.audioShort, tag: entry.audioTag, name: `${item.name} 的原声`, kind: "audio" });
      }
    }
    return list;
  }

  updateMention() {
    if (this.$ta.readOnly) return this.closeMention();
    const caret = this.$ta.selectionStart ?? 0;
    const before = this.$ta.value.slice(0, caret);
    const match = before.match(/@([^\s@]{0,12})$/);
    if (!match) return this.closeMention();

    const keyword = match[1].toLowerCase();
    const all = this.mentionEntries();
    const list = all.filter(
      (e) =>
        !keyword ||
        e.insert.toLowerCase().includes(keyword) ||
        e.tag.toLowerCase().includes(keyword) ||
        String(e.name).toLowerCase().includes(keyword) ||
        (keyword.startsWith("图") && e.kind === "image") ||
        (keyword.startsWith("视频") && e.kind === "video") ||
        (keyword.startsWith("音") && e.kind === "audio")
    );
    if (!list.length) return this.closeMention();

    this.mention = { open: true, start: caret - match[0].length, list, active: 0 };
    this.$at.hidden = false;
    this.renderMention();
  }

  renderMention() {
    const { list, active } = this.mention;
    this.$at.innerHTML = list
      .map(
        (e, i) => `<div class="pl-at-item${i === active ? " active" : ""}" data-i="${i}">
          <b>${esc(e.insert)}</b><span>${esc(e.name)}</span></div>`
      )
      .join("");
    this.$at.querySelectorAll(".pl-at-item").forEach((el) => {
      el.addEventListener("mousedown", (event) => {
        event.preventDefault();
        this.chooseMention(Number(el.dataset.i));
      });
    });
    const activeEl = this.$at.querySelector(".pl-at-item.active");
    activeEl?.scrollIntoView({ block: "nearest" });
  }

  closeMention() {
    this.mention.open = false;
    this.$at.hidden = true;
  }

  /**
   * 光标前出现连续两个空格时合并成一个。
   * 典型场景：选中 @图1 时已自动补了尾空格，用户又顺手敲了一个 → 「@图1  的女孩」。
   */
  collapseDoubleSpace() {
    const ta = this.$ta;
    const pos = ta.selectionStart;
    const v = ta.value;
    if (pos === null || pos < 2) return;
    if (v[pos - 1] !== " " || v[pos - 2] !== " ") return;
    ta.value = v.slice(0, pos - 1) + v.slice(pos);
    ta.setSelectionRange(pos - 1, pos - 1);
  }

  chooseMention(index) {
    const entry = this.mention.list[index];
    if (!entry) return;
    const caret = this.$ta.selectionStart ?? this.$ta.value.length;
    const head = this.$ta.value.slice(0, this.mention.start);
    const tail = this.$ta.value.slice(caret);
    // 后面已经紧跟空白就不再多补一个空格
    const inserted = entry.insert + (/^\s/.test(tail) ? "" : " ");
    this.$ta.value = head + inserted + tail;
    const pos = (head + inserted).length;
    this.$ta.setSelectionRange(pos, pos);
    this.$ta.focus();
    this.writePrompt();
    this.closeMention();
  }

  insertMention(text) {
    if (!text) return;
    if (this.$ta.readOnly) {
      this.notify("提示词来自外部文本节点，@ 引用请写在那个节点里", "err");
      return;
    }
    const caret = this.$ta.selectionStart ?? this.$ta.value.length;
    const head = this.$ta.value.slice(0, caret);
    const tail = this.$ta.value.slice(caret);
    const pad = head && !/\s$/.test(head) ? " " : "";
    const inserted = pad + text + (/^\s/.test(tail) ? "" : " ");
    this.$ta.value = head + inserted + tail;
    const pos = (head + inserted).length;
    this.$ta.setSelectionRange(pos, pos);
    this.$ta.focus();
    this.writePrompt();
  }

  onPromptKey(event) {
    // 不要把这些按键冒泡到 canvas，否则会触发工作流快捷键
    event.stopPropagation();
    if (this.mention.open) {
      const count = this.mention.list.length;
      if (event.key === "ArrowDown") {
        this.mention.active = (this.mention.active + 1) % count;
        this.renderMention();
        event.preventDefault();
        return;
      }
      if (event.key === "ArrowUp") {
        this.mention.active = (this.mention.active - 1 + count) % count;
        this.renderMention();
        event.preventDefault();
        return;
      }
      if (event.key === "Enter" || event.key === "Tab") {
        this.chooseMention(this.mention.active);
        event.preventDefault();
        return;
      }
      if (event.key === "Escape") {
        this.closeMention();
        event.preventDefault();
        return;
      }
    }
    if (event.key === "Escape") this.$ta.blur();
  }

  /* ------------------------------------------------------- 执行回显 */

  onExecuted(message) {
    const prompt = message?.compiled_prompt?.[0] ?? message?.compiled_prompt;
    const summary = message?.summary?.[0] ?? message?.summary;
    const mode = message?.mode?.[0] ?? message?.mode;
    if (mode && MODE_LABELS[mode] && mode !== this.mode) {
      this.mode = mode;
      this.render();
    }
    if (prompt) {
      this.$out.hidden = false;
      this.$out.textContent = String(prompt);
      this.$out.title = summary ? `${summary}\n\n${prompt}` : String(prompt);
    }
  }
}

/* ------------------------------------------------------------------ 注册 */

app.registerExtension({
  name: "PixLion.H3max",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    // 四个节点共用这套面板：旧的三合一素材库 + 图片库 / 音频库 / 视频库
    if (!LIBRARY_PROFILES[nodeData.name]) return;

    const originalCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = originalCreated?.apply(this, arguments);
      injectStyles();

      // 原生 widget 只作为数据载体，界面由 DOM 面板接管
      for (const name of ["mode", "prompt", "media_data", "video_max_edge", "append_legend"]) {
        const widget = getWidget(this, name);
        if (!widget) continue;
        widget.computeSize = () => [0, -4];
        widget.hidden = true;
      }

      const root = document.createElement("div");
      const domWidget = this.addDOMWidget(UI_WIDGET, UI_WIDGET, root, {
        hideOnZoom: false,
        // 给内容最小高度，不能给 _uiHeight：后者跟着节点走，返回它节点就再也拖不小了
        getMinHeight: () =>
          this._pixlionUI?._minPanel || LIBRARY_PROFILES[this.type]?.height || UI_HEIGHT,
        getValue: () => "",
        setValue: () => {},
        serialize: false,
      });
      // 实际高度跟着节点剩余空间，框架按这个把 DOM widget 铺满节点
      domWidget.computeSize = (width) => [
        width,
        (this._pixlionUI?._uiHeight || LIBRARY_PROFILES[this.type]?.height || UI_HEIGHT) + 8,
      ];

      this._pixlionUI = new MediaLoaderUI(this, root);
      const width = Math.max(this.size?.[0] || 0, 520);
      // 提示词框可能被拖高过，初始高度要带上这段增量
      const extra = this._pixlionUI.promptExtra();
      const base = this._pixlionUI._minPanel || LIBRARY_PROFILES[this.type]?.height || UI_HEIGHT;
      const height = Math.max(this.size?.[1] || 0, base + 46 + extra);
      this.setSize([width, height]);
      this._pixlionUI.syncPanel();
      // 插槽数量要到第一次布局才知道，布局完再校一次「装不装得下」
      requestAnimationFrame(() => this._pixlionUI?.syncPanel());
      setTimeout(() => this._pixlionUI?.syncPanel(), 60);
      return result;
    };

    // 拖节点右下角缩放：面板要跟着铺满，内容靠 flex/grid 自己重排
    const originalResize = nodeType.prototype.onResize;
    nodeType.prototype.onResize = function () {
      const result = originalResize?.apply(this, arguments);
      this._pixlionUI?.syncPanel();
      return result;
    };

    /**
     * litegraph 拖拽缩放时把 `node.computeSize()[1]` 当**下限**：
     * `size[1] = Math.max(computeSize()[1], 你拖到的高度)`。
     * 而 `node.computeSize()` 是把每个 widget 的 `computeSize` 加起来 —— 我们的 DOM widget
     * 返回的是「当前面板高度」（这样它才能铺满节点），于是节点一拖大，下限就跟着变成当前高度，
     * 再也拖不回去。这里把交出去的高度改回「内容最小高度」：
     * 面板该铺多满仍由 `domWidget.computeSize` 决定，两者分工不同。
     */
    const originalComputeSize = nodeType.prototype.computeSize;
    nodeType.prototype.computeSize = function () {
      const size = originalComputeSize?.apply(this, arguments);
      const ui = this._pixlionUI;
      const width = size?.[0] || this.size?.[0] || 520;
      let height = size?.[1];

      if (typeof height !== "number") {
        // 没有原生实现（预览环境 / 老前端）：直接按内容算
        height = ui ? ui.chrome() + (ui._minPanel || UI_HEIGHT) + 8 : UI_HEIGHT + 46;
      } else if (ui) {
        const extra = (ui._uiHeight || ui._minPanel || UI_HEIGHT) - (ui._minPanel || UI_HEIGHT);
        if (extra > 0) height = Math.max(0, height - extra);
      }

      const result = size || [width, height];
      result[0] = width;
      result[1] = height;
      return result;
    };

    // prompt_text 接线 / 断线时刷新只读态
    const originalConnChange = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function (type, index, connected, linkInfo, ioSlot) {
      const result = originalConnChange?.apply(this, arguments);
      const name = ioSlot?.name ?? this.inputs?.[index]?.name;
      if (type === 1 && name === "prompt_text") {
        this._pixlionUI?.syncPromptSource();
      }
      return result;
    };

    // 输出口数量以当前定义为上限：旧工作流里的这个节点可能还留着已经删掉的输出口
    // （素材库的输出一路在收：5 路 → 2 路，载入更早存的图会在末尾多挂几个没用的幽灵口），
    // 这里把超出定义、且没连线的尾巴裁掉，旧工作流不用手动重加节点。
    const expectedOutputs = Array.isArray(nodeData.output_name) ? nodeData.output_name.length : 0;
    const trimGhostOutputs = (node) => {
      if (!expectedOutputs || !node.outputs) return;
      while (
        node.outputs.length > expectedOutputs &&
        !(node.outputs[node.outputs.length - 1]?.links?.length)
      ) {
        node.removeOutput(node.outputs.length - 1);
      }
    };

    const originalConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (info) {
      const result = originalConfigure?.apply(this, arguments);
      trimGhostOutputs(this);
      setTimeout(() => this._pixlionUI?.readState(), 0);
      return result;
    };

    const originalRemoved = nodeType.prototype.onRemoved;
    nodeType.prototype.onRemoved = function () {
      this._pixlionUI = null;
      return originalRemoved?.apply(this, arguments);
    };

    const originalExecuted = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      const result = originalExecuted?.apply(this, arguments);
      this._pixlionUI?.onExecuted(message);
      return result;
    };
  },
});
