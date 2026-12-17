/**
 * PixLion 提示词节点 · 前端
 *  - 大号 textarea，底边一条把手可拖高，节点跟着长
 *  - 输入 @ 弹出素材菜单，每一项带缩略图（图片走 /view，视频抽帧走 /pixlion/media/thumb）
 *  - 素材从上游「🦁 素材库」节点的 media_data widget 实时读取，
 *    编号规则与素材库、后端 prompt_compile.tag_map() 三处保持一致
 *
 * 为什么读上游 widget 而不是等后端返回：@ 菜单要在输入时立刻出候选，
 * 走一次后端往返太慢。素材清单在前端本来就有（media_data），直接读最省事。
 */

const { app } = window.comfyAPI.app;
const { api } = window.comfyAPI.api;

const NODE_CLASS = "PixLionPrompt";
const STYLE_ID = "pixlion-prompt-style";

const MODE_IMAGE = "image";
const MODE_REFERENCE = "reference";
const MODE_BY_LABEL = { "图生 / 首尾帧": MODE_IMAGE, "参考生视频": MODE_REFERENCE };
// 图生模式最多两张：首帧、尾帧各一。具体是哪两张由素材库里的 role 决定（见 pickKeyframes）

// 面板高度：PROMPT_H_MIN 必须与 CSS 里 .pp-ta 的 min-height 一致
const PROMPT_H_MIN = 140;
const PROMPT_H_MAX = 720;
const UI_HEIGHT = 250;
const H_KEY = "pixlionPromptBoxHeight";

/* ---------------------------------------------------------------- 小工具 */

const getWidget = (node, name) => node.widgets?.find((w) => w.name === name);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, Number(v) || 0));
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function mediaUrl(file) {
  const parts = String(file || "").replace(/\\/g, "/").split("/");
  const filename = parts.pop();
  return api.apiURL(
    `/view?filename=${encodeURIComponent(filename)}&subfolder=${encodeURIComponent(parts.join("/"))}&type=input`
  );
}

function thumbUrl(item) {
  const t = Number(item?.start) || 0;
  return api.apiURL(
    `/pixlion/media/thumb?file=${encodeURIComponent(item.file)}&kind=${item.kind}&t=${t.toFixed(2)}`
  );
}

/** @ 菜单里那一小块预览图：图片用原图，视频用抽帧，音频给个音符。 */
function previewHtml(item) {
  const kind = String(item?.kind || "");
  if (kind === "image") {
    return `<span class="pp-thumb"><img loading="lazy" src="${esc(mediaUrl(item.file))}" alt=""></span>`;
  }
  if (kind === "video") {
    return `<span class="pp-thumb"><img loading="lazy" src="${esc(thumbUrl(item))}" alt=""><i>▶</i></span>`;
  }
  return `<span class="pp-thumb audio">🎵</span>`;
}

/* ------------------------------------------------------------------ 样式 */

function injectStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = `
  .pp-root { display:flex; flex-direction:column; gap:7px; height:100%; padding:8px; box-sizing:border-box;
    color:var(--fg-color,#222); font:12.5px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; overflow:hidden;
    background:rgba(128,128,128,.07); border-radius:8px; }
  .pp-root * { box-sizing:border-box; }
  /* 作者样式里的 display 会盖掉 UA 的 [hidden]{display:none}，显式兜一层 */
  .pp-root [hidden], .pp-at[hidden] { display:none !important; }
  .pp-root button { font:inherit; cursor:pointer; border-radius:6px; border:1px solid rgba(128,128,128,.45);
    background:rgba(128,128,128,.10); color:inherit; padding:2px 8px; }
  .pp-root button:hover { background:rgba(128,128,128,.22); }

  /* 顶栏 */
  .pp-head { display:flex; align-items:center; gap:7px; flex:0 0 auto; }
  .pp-brand { font-weight:700; font-size:13px; white-space:nowrap; }
  .pp-src { margin-left:auto; font-size:10.5px; color:#8a8a8a; white-space:nowrap;
    background:rgba(128,128,128,.12); border-radius:5px; padding:1px 6px; }
  .pp-src.bad { color:#c9873a; border:1px solid rgba(200,150,60,.42); background:rgba(200,150,60,.12); }
  .pp-src em { font-style:normal; color:#3ee0d5; font-family:ui-monospace,Consolas,monospace; }

  /* 文本框：边框放在 .pp-wrap 上，这样「引用胶囊」能待在框里面（和用户看到的参考节点一致） */
  .pp-wrap { position:relative; flex:0 0 auto; display:flex; flex-direction:column; overflow:hidden;
    border:1px solid rgba(128,128,128,.45); border-radius:8px; background:rgba(128,128,128,.14); }
  .pp-wrap:focus-within { border-color:#4a90e2; box-shadow:0 0 0 2px rgba(74,144,226,.18); }
  .pp-ta { display:block; width:100%; height:${PROMPT_H_MIN}px; min-height:${PROMPT_H_MIN}px;
    max-height:${PROMPT_H_MAX}px; resize:none; overflow:auto; padding:7px 9px;
    border:none; background:transparent; color:inherit; outline:none;
    font:12.5px/1.6 ui-monospace,Consolas,"Courier New",monospace; }
  .pp-ta::placeholder { color:#8a8a8a; }
  .pp-grip { height:11px; margin-top:-3px; cursor:ns-resize; display:flex; align-items:center;
    justify-content:center; touch-action:none; flex:0 0 auto; }
  .pp-grip::before { content:""; width:44px; height:3px; border-radius:2px;
    background:rgba(128,128,128,.45); transition:background .12s, width .12s; }
  .pp-grip:hover::before, .pp-grip.on::before { background:#4a90e2; width:64px; }

  /* @ 菜单
     挂在 body 上而不是节点里：菜单要浮在文本框外面，留在节点里会被节点边界裁掉。
     坐标按文本框的 rect 现算，下面放不下就翻到上方。 */
  .pp-at { position:fixed; z-index:9999; max-height:320px; overflow:auto;
    background:var(--comfy-menu-bg,var(--bg-color,#fff)); border:1px solid rgba(128,128,128,.5);
    border-radius:8px; box-shadow:0 12px 32px rgba(0,0,0,.34); padding:4px;
    box-sizing:border-box; font:12.5px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; }
  .pp-at * { box-sizing:border-box; }
  .pp-at-item { display:flex; gap:8px; align-items:center; padding:4px 6px; border-radius:6px; cursor:pointer; }
  .pp-at-item.active, .pp-at-item:hover { background:rgba(74,144,226,.2); }
  .pp-thumb { flex:0 0 auto; width:48px; height:34px; border-radius:5px; overflow:hidden; position:relative;
    background:rgba(0,0,0,.34); border:1px solid rgba(128,128,128,.3); display:flex;
    align-items:center; justify-content:center; font-size:15px; }
  .pp-thumb img { width:100%; height:100%; object-fit:cover; display:block; }
  .pp-thumb i { position:absolute; left:50%; top:50%; transform:translate(-50%,-50%);
    font-style:normal; font-size:10px; color:#fff; text-shadow:0 1px 3px rgba(0,0,0,.85); }
  .pp-at-text { min-width:0; display:flex; flex-direction:column; gap:1px; line-height:1.35; }
  .pp-at-line { display:flex; align-items:center; gap:6px; min-width:0; }
  .pp-at-line b { font-family:ui-monospace,Consolas,monospace; color:#3ee0d5; font-size:11.5px; }
  .pp-at-line code { font-family:ui-monospace,Consolas,monospace; font-size:10px; color:#8a8a8a; }
  .pp-at-name { font-size:10.5px; color:#8a8a8a; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .pp-at-empty { padding:9px; font-size:11px; color:#8a8a8a; text-align:center; line-height:1.5; }

  /* 框内的引用胶囊：缩略图 + @图N + 标签。
     文字用青绿（#0ABAB5 系），和素材库那边「音频」按钮同一套色，图片/视频/音频靠缩略图区分。
     纯 textarea 改不了单个词的颜色，所以引用信息用「胶囊」承载，不用给文字上色。 */
  .pp-chips { display:flex; gap:5px; flex-wrap:wrap; padding:6px 7px; border-bottom:1px solid rgba(128,128,128,.18);
    background:rgba(128,128,128,.06); }
  .pp-chips:empty { display:none; }
  .pp-chip { display:inline-flex; align-items:center; gap:5px; font-size:10.5px; line-height:1;
    padding:2px 8px 2px 3px; border-radius:999px; cursor:pointer;
    border:1px solid rgba(10,186,181,.55); background:rgba(10,186,181,.13); }
  .pp-chip-th { flex:0 0 auto; width:17px; height:17px; border-radius:4px; overflow:hidden;
    background:rgba(0,0,0,.32); display:flex; align-items:center; justify-content:center; font-size:10px; }
  .pp-chip-th img { width:100%; height:100%; object-fit:cover; display:block; }
  .pp-chip b { font-family:ui-monospace,Consolas,monospace; font-weight:600; color:#3ee0d5; }
  .pp-chip em { font-style:normal; color:#7f9a99; }
  .pp-chip:hover { background:rgba(10,186,181,.28); border-color:rgba(10,186,181,.9); }

  /* 底部：编译预览 + 选项 */
  .pp-foot { display:flex; align-items:center; gap:10px; flex:0 0 auto; font-size:11px; color:#8a8a8a; }
  .pp-foot label { display:flex; align-items:center; gap:5px; cursor:pointer; white-space:nowrap; }
  .pp-count { margin-left:auto; white-space:nowrap; }
  .pp-out { flex:0 0 auto; font-size:10.5px; color:#8a8a8a; max-height:64px; overflow:auto;
    white-space:pre-wrap; border-left:2px solid rgba(74,144,226,.5); padding-left:7px; }
  .pp-out b { color:#2f7ad6; font-weight:600; }
  `;
  document.head.appendChild(style);
}

/* ------------------------------------------------------------------ 面板 */

class PromptUI {
  constructor(node, root) {
    this.node = node;
    this.root = root;
    this.mention = { open: false, start: 0, list: [], active: 0 };
    this.up = { items: [], mode: MODE_REFERENCE, connected: false, raw: "" };
    this._uiHeight = UI_HEIGHT;
    this.build();
    this.readState();
  }

  get promptWidget() {
    return getWidget(this.node, "prompt");
  }

  /* ------------------------------------------------------- 结构 */

  build() {
    this.root.className = "pp-root";
    this.root.innerHTML = `
      <div class="pp-head">
        <span class="pp-brand">🦁 提示词</span>
        <span class="pp-src bad"></span>
      </div>
      <div class="pp-wrap">
        <div class="pp-chips"></div>
        <textarea class="pp-ta" spellcheck="false"
          placeholder="描述画面内容；输入 @ 引用素材库里的图片 / 视频 / 音频……"></textarea>
        <div class="pp-at" hidden></div>
      </div>
      <div class="pp-grip" title="拖动调整高度，双击复原"></div>
      <div class="pp-out" hidden></div>
      <div class="pp-foot">
        <label title="把「标签 = 文件名」的对照表追加到提示词末尾">
          <input type="checkbox" class="pp-legend"> 追加素材清单</label>
        <span class="pp-count"></span>
      </div>`;

    this.$src = this.root.querySelector(".pp-src");
    this.$ta = this.root.querySelector(".pp-ta");
    this.$at = this.root.querySelector(".pp-at");
    this.$grip = this.root.querySelector(".pp-grip");
    this.$chips = this.root.querySelector(".pp-chips");
    this.$out = this.root.querySelector(".pp-out");
    this.$legend = this.root.querySelector(".pp-legend");
    this.$count = this.root.querySelector(".pp-count");

    this.$ta.addEventListener("input", () => {
      this.collapseDoubleSpace();
      this.writePrompt();
      this.updateMention();
    });
    this.$ta.addEventListener("click", () => this.updateMention());
    this.$ta.addEventListener("blur", () => setTimeout(() => this.closeMention(), 140));
    this.$ta.addEventListener("keydown", (e) => this.onPromptKey(e));
    this.$ta.addEventListener("keyup", (e) => {
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) this.updateMention();
    });

    this.$grip.addEventListener("pointerdown", (e) => this.onGripDown(e));
    this.$grip.addEventListener("dblclick", () => this.setPromptHeight(0));

    this.$chips.addEventListener("click", (e) => {
      const chip = e.target.closest(".pp-chip");
      if (!chip) return;
      this.insertMention(chip.dataset.insert);
    });

    this.$legend.addEventListener("change", () => {
      const w = getWidget(this.node, "append_legend");
      if (w) w.value = !!this.$legend.checked;
      this.node.setDirtyCanvas?.(true, false);
    });

    this.refreshUpstream();
  }

  /* ------------------------------------------------------- 状态读写 */

  readState() {
    if (this.promptWidget) this.$ta.value = this.promptWidget.value || "";
    this.$legend.checked = !!getWidget(this.node, "append_legend")?.value;
    const h = Number(this.node.properties?.[H_KEY]) || 0;
    this.$ta.style.height = h > 0 ? `${clamp(h, PROMPT_H_MIN, PROMPT_H_MAX)}px` : `${PROMPT_H_MIN}px`;
    this.refreshUpstream();
    this.syncHeight();
  }

  writePrompt() {
    if (this.promptWidget) this.promptWidget.value = this.$ta.value;
    this.node.setDirtyCanvas?.(true, false);
  }

  /* ------------------------------------------------------- 上游素材库 */

  /**
   * 只做「顺线找上游 + 取 widget 值」，不解析 JSON。
   * 这个方法每帧都会被 onDrawForeground 调一次，所以必须便宜。
   */
  probe() {
    const empty = { node: null, raw: "", modeLabel: "" };
    const input = this.node.inputs?.find((i) => i.name === "media");
    const link = input?.link;
    if (link === null || link === undefined || link === -1) return empty;

    const graph = this.node.graph || app.graph;
    let info = null;
    if (typeof link === "object") info = link;
    else if (graph?.links?.get) info = graph.links.get(link);
    else if (graph?.links) info = graph.links[link];

    const originId = info?.origin_id;
    if (originId === undefined || originId === null) return empty;
    const node = graph?.getNodeById?.(originId) || graph?._nodes_by_id?.[originId];
    if (!node) return empty;

    return {
      node,
      raw: String(getWidget(node, "media_data")?.value ?? ""),
      modeLabel: String(getWidget(node, "mode")?.value ?? ""),
    };
  }

  /**
   * 刷新上游快照。@ 菜单打开时、连线变化时、以及画布重绘时调用；
   * 用 raw 字符串做幂等判断（widget.value 变化时是新字符串，引用比较就够），
   * 上游没变就不解析 JSON、不动 DOM。
   */
  refreshUpstream() {
    const p = this.probe();
    if (p.node === this._upNode && p.raw === this._upRaw && p.modeLabel === this._upModeLabel) return;
    this._upNode = p.node;
    this._upRaw = p.raw;
    this._upModeLabel = p.modeLabel;

    let parsed = [];
    try {
      const data = JSON.parse(p.raw || "[]");
      parsed = Array.isArray(data) ? data : data?.items || [];
    } catch {
      parsed = [];
    }
    this.up = {
      connected: !!p.node,
      mode: MODE_BY_LABEL[p.modeLabel] || MODE_REFERENCE,
      items: parsed
        .filter((it) => it && it.file && it.kind)
        .map((it) => ({
          id: it.id || `${it.kind}:${it.file}`,
          kind: it.kind,
          file: it.file,
          name: it.name || String(it.file).split("/").pop(),
          start: Number(it.start) || 0,
          keepAudio: it.keepAudio !== false,
          hasAudio: !!it.hasAudio,
        })),
    };
    this.renderSource();
  }

  renderSource() {
    const { items, connected, mode } = this.up;
    if (!connected) {
      this.$src.classList.add("bad");
      this.$src.textContent = "未接素材库 · @ 不可用";
    } else {
      const images = items.filter((i) => i.kind === "image");
      const videos = items.filter((i) => i.kind === "video");
      const audios = items.filter((i) => i.kind === "audio");
      let usable = images.length + videos.length + audios.length;
      let extra = "";
      if (mode === MODE_IMAGE) {
        const { first, last } = this.pickKeyframes();
        usable = (first ? 1 : 0) + (last ? 1 : 0);
        const rest = images.length - usable;
        extra = rest > 0 ? `（${rest} 张没设首尾帧，不参与）` : "";
      }
      this.$src.classList.toggle("bad", usable === 0);
      this.$src.innerHTML =
        usable === 0
          ? "已接素材库 · 里面还没有素材"
          : `已接素材库 <em>${usable}</em> 个可用` + extra;
    }
    this.renderChips();
  }

  /* ------------------------------------------------------- 编号（与后端一致） */

  /** 和后端 `pick_keyframes()` 同一套规则：先看 role，都没标才回落成前两张。 */
  pickKeyframes() {
    const images = this.up.items.filter((i) => i.kind === "image");
    const first = images.find((i) => i.role === "first") || null;
    const last = images.find((i) => i.role === "last") || null;
    if (first || last) return { first, last, auto: false };
    return { first: images[0] || null, last: images[1] || null, auto: true };
  }

  tags() {
    const map = new Map();
    const images = this.up.items.filter((i) => i.kind === "image");

    if (this.up.mode === MODE_IMAGE) {
      const { first, last, auto } = this.pickKeyframes();
      const picked = [first, last].filter(Boolean);
      picked.forEach((it, i) => {
        map.set(it.id, {
          short: `@图${i + 1}`,
          role: it === first ? "首帧" : "尾帧",
          autoRole: auto,
          tag: "",
          noTag: true,
          item: it,
        });
      });
      images
        .filter((it) => !picked.some((p) => p.id === it.id))
        .forEach((it) => map.set(it.id, { short: "", tag: "", noTag: true, over: true, item: it }));
      this.up.items
        .filter((i) => i.kind !== "image")
        .forEach((it) => map.set(it.id, { short: "", tag: "", noTag: true, unused: true, item: it }));
      return map;
    }

    const videos = this.up.items.filter((i) => i.kind === "video");
    const audios = this.up.items.filter((i) => i.kind === "audio");
    let audio = 0;
    images.forEach((it, i) => map.set(it.id, { tag: `<Picture ${i + 1}>`, short: `@图${i + 1}`, item: it }));
    videos.forEach((it, i) => {
      const entry = { tag: `<Video ${i + 1}>`, short: `@视频${i + 1}`, item: it };
      if (it.keepAudio && it.hasAudio) {
        audio += 1;
        entry.audioTag = `<Audio ${audio}>`;
        entry.audioShort = `@视频${i + 1}原声`;
      }
      map.set(it.id, entry);
    });
    audios.forEach((it) => {
      audio += 1;
      map.set(it.id, { tag: `<Audio ${audio}>`, short: `@音频${audio}`, isAudio: true, item: it });
    });
    return map;
  }

  mentionEntries() {
    const map = this.tags();
    const list = [];
    for (const item of this.up.items) {
      const entry = map.get(item.id);
      if (!entry?.short) continue;
      list.push({
        insert: entry.short,
        tag: entry.tag || entry.role || "不参与",
        name: item.name,
        kind: item.kind,
        item,
      });
      if (entry.audioShort) {
        list.push({
          insert: entry.audioShort,
          tag: entry.audioTag,
          name: `${item.name} 的原声`,
          kind: "audio",
          item,
        });
      }
    }
    return list;
  }

  /** 胶囊里那颗 17px 小图：图片走 /view、视频抽帧、音频用 🎵。拉不到图也不至于空一块。 */
  chipThumb(item) {
    const kind = String(item?.kind || "");
    if (kind === "image" && item.file) return `<img loading="lazy" src="${esc(mediaUrl(item.file))}" alt="">`;
    if (kind === "video" && item.file) return `<img loading="lazy" src="${esc(thumbUrl(item))}" alt="">`;
    return "🎵";
  }

  renderChips() {
    const list = this.mentionEntries();
    this.$chips.innerHTML = list
      .map(
        (e) => `<span class="pp-chip" data-insert="${esc(e.insert)}"
             title="${esc(e.name)} → ${esc(e.tag)}"><span class="pp-chip-th">${this.chipThumb(e.item)}</span><b>${esc(
          e.insert
        )}</b><em>${esc(e.tag)}</em></span>`
      )
      .join("");
    this.$count.textContent = list.length ? `${list.length} 个引用可用` : "";
    // chips 行数会变，高度得跟着重量一次（推迟一帧，避开正在进行的绘制）
    this.queueHeightSync();
  }

  queueHeightSync() {
    if (this._hSync) return;
    this._hSync = requestAnimationFrame(() => {
      this._hSync = 0;
      this.syncHeight();
    });
  }

  /* ------------------------------------------------------- @ 菜单 */

  /** 把菜单挪到 body 上（只做一次），这样不会被节点边界裁掉。 */
  attachMenu() {
    if (this.$at.parentElement === document.body) return;
    document.body.appendChild(this.$at);
  }

  /** 按文本框位置算菜单坐标，下面放不下就翻到上方。 */
  positionMenu() {
    const box = this.$ta.getBoundingClientRect();
    const menu = this.$at;
    menu.style.left = `${Math.round(box.left + 6)}px`;
    menu.style.width = `${Math.round(Math.max(220, box.width - 12))}px`;
    const height = Math.min(320, menu.scrollHeight || 320);
    const below = box.bottom + 6;
    const above = box.top - 6 - height;
    menu.style.top = below + height > window.innerHeight - 8 && above > 8
      ? `${Math.round(above)}px`
      : `${Math.round(below)}px`;
  }

  detachMenu() {
    this.$at?.remove();
  }

  updateMention() {
    this.refreshUpstream();
    this.attachMenu();

    if (!this.up.connected) {
      this.mention = { open: true, start: this.$ta.selectionStart ?? 0, list: [], active: 0 };
      this.$at.hidden = false;
      this.$at.innerHTML =
        `<div class="pp-at-empty">还没接素材库。<br>把「🦁 素材库」的 素材库 输出接到本节点的 media，@ 才能用。</div>`;
      this.positionMenu();
      return;
    }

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
    if (!list.length) {
      const el = this.$at.querySelector(".pp-at-item.active");
      el?.scrollIntoView({ block: "nearest" });
      return;
    }
    this.$at.innerHTML = list
      .map(
        (e, i) => `<div class="pp-at-item${i === active ? " active" : ""}" data-i="${i}">
          ${previewHtml(e.item)}
          <span class="pp-at-text">
            <span class="pp-at-line"><b>${esc(e.insert)}</b><code>${esc(e.tag)}</code></span>
            <span class="pp-at-name">${esc(e.name)}</span>
          </span>
        </div>`
      )
      .join("");
    this.$at.querySelectorAll(".pp-at-item").forEach((el) => {
      el.addEventListener("mousedown", (event) => {
        event.preventDefault();
        this.chooseMention(Number(el.dataset.i));
      });
    });
    const activeEl = this.$at.querySelector(".pp-at-item.active");
    activeEl?.scrollIntoView({ block: "nearest" });
    this.positionMenu();
  }

  closeMention() {
    this.mention.open = false;
    this.$at.hidden = true;
  }

  /** 光标前出现连续两个空格时合并成一个（选中 @ 时已自动补了尾空格）。 */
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
    // 不要把按键冒泡到 canvas，否则会触发工作流快捷键
    event.stopPropagation();
    if (this.mention.open && this.mention.list.length) {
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
    }
    if (event.key === "Escape") {
      if (this.mention.open) {
        this.closeMention();
        event.preventDefault();
        return;
      }
      this.$ta.blur();
    }
  }

  /* ------------------------------------------------------- 高度 */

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
      this.setPromptHeight(this.$ta.offsetHeight);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  /** height 传 0 表示还原成 CSS 默认高度。 */
  setPromptHeight(height, opts = {}) {
    const want = Number(height) || 0;
    this.$ta.style.height = want > 0 ? `${clamp(want, PROMPT_H_MIN, PROMPT_H_MAX)}px` : `${PROMPT_H_MIN}px`;
    if (opts.save !== false) {
      this.node.properties = this.node.properties || {};
      this.node.properties[H_KEY] = want > 0 ? Math.round(this.$ta.offsetHeight) : 0;
    }
    this.syncHeight();
  }

  /**
   * 面板的真实内容高度。
   * 不能用常量：chips 会随素材数量换成 2~4 行，节点窄了又换行更多，
   * 写死高度就会把底部「追加素材清单」那行裁掉。这里直接量各子块。
   */
  contentHeight() {
    const root = this.root;
    if (!root?.children?.length) return UI_HEIGHT;
    const cs = getComputedStyle(root);
    const gap = parseFloat(cs.rowGap) || 0;
    const pad = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
    let h = 0;
    let n = 0;
    for (const el of root.children) {
      if (el.hidden || !el.offsetHeight) continue;
      h += el.offsetHeight;
      n += 1;
    }
    if (!n) return UI_HEIGHT;
    return Math.ceil(h + gap * (n - 1) + pad + 1);
  }

  /** DOM 面板在节点里的纵向起点：标题栏 + 插槽那一段，取布局后的 last_y 最准。 */
  chrome() {
    const y = getWidget(this.node, "pp_ui")?.last_y;
    return Number.isFinite(y) && y > 0 ? y + 6 : 40;
  }

  ensureFit() {
    const need = this.chrome() + (this._uiHeight || UI_HEIGHT);
    if ((this.node.size?.[1] || 0) + 0.5 < need) {
      this.node.setSize([this.node.size?.[0] || 460, need]);
      this.node.setDirtyCanvas?.(true, false);
    }
  }

  syncHeight() {
    const need = Math.max(UI_HEIGHT, this.contentHeight());
    const delta = Math.round(need - this._uiHeight);
    if (Math.abs(delta) >= 4) {
      this._uiHeight = Math.round(need);
      const node = this.node;
      const width = node.size?.[0] || 460;
      node.setSize([width, Math.max(UI_HEIGHT, (node.size?.[1] || 0) + delta)]);
      node.setDirtyCanvas?.(true, false);
    }
    this.ensureFit();
  }

  /* ------------------------------------------------------- 执行回显 */

  onExecuted(message) {
    const prompt = message?.compiled_prompt?.[0] ?? message?.compiled_prompt;
    const summary = message?.summary?.[0] ?? message?.summary;
    if (prompt) {
      this.$out.hidden = false;
      this.$out.innerHTML = `<b>编译：</b>${esc(prompt)}`;
      this.$out.title = summary ? `${summary}\n\n${prompt}` : String(prompt);
    }
  }
}

/* ------------------------------------------------------------------ 注册 */

app.registerExtension({
  name: "PixLion.H3max.Prompt",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_CLASS) return;

    const originalCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = originalCreated?.apply(this, arguments);
      injectStyles();

      // 原生 widget 只作为数据载体，界面由 DOM 面板接管
      for (const name of ["prompt", "append_legend"]) {
        const widget = getWidget(this, name);
        if (!widget) continue;
        widget.computeSize = () => [0, -4];
        widget.hidden = true;
      }

      const root = document.createElement("div");
      const domWidget = this.addDOMWidget("pp_ui", "pp_ui", root, {
        hideOnZoom: false,
        getMinHeight: () => this._pixlionPrompt?._uiHeight || UI_HEIGHT,
        getValue: () => "",
        setValue: () => {},
        serialize: false,
      });
      domWidget.computeSize = (width) => [width, (this._pixlionPrompt?._uiHeight || UI_HEIGHT) + 8];

      this._pixlionPrompt = new PromptUI(this, root);
      const width = Math.max(this.size?.[0] || 0, 460);
      const need = Math.max(UI_HEIGHT, this._pixlionPrompt.contentHeight());
      this._pixlionPrompt._uiHeight = need;
      this.setSize([width, Math.max(this.size?.[1] || 0, need + 40)]);
      // 插槽数量和 chips 行数都要等首次布局才知道，布局完再校一次
      requestAnimationFrame(() => this._pixlionPrompt?.syncHeight());
      setTimeout(() => {
        this._pixlionPrompt?.syncHeight();
        this._pixlionPrompt?.ensureFit();
      }, 60);
      return result;
    };

    // 接线 / 断线后重新读上游素材
    const originalConnChange = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function (type, index, connected, linkInfo, ioSlot) {
      const result = originalConnChange?.apply(this, arguments);
      const name = ioSlot?.name ?? this.inputs?.[index]?.name;
      if (type === 1 && name === "media") this._pixlionPrompt?.refreshUpstream();
      return result;
    };

    // 上游素材增删不会触发本节点的任何回调，靠重绘时比对 media_data 字符串兜住
    const originalDraw = nodeType.prototype.onDrawForeground;
    nodeType.prototype.onDrawForeground = function (ctx) {
      this._pixlionPrompt?.refreshUpstream();
      return originalDraw?.apply(this, arguments);
    };

    const originalConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (info) {
      const result = originalConfigure?.apply(this, arguments);
      setTimeout(() => this._pixlionPrompt?.readState(), 0);
      return result;
    };

    const originalRemoved = nodeType.prototype.onRemoved;
    nodeType.prototype.onRemoved = function () {
      // @ 菜单挂在 body 上，删节点时要自己收走，不然会留在页面上
      this._pixlionPrompt?.detachMenu();
      this._pixlionPrompt = null;
      return originalRemoved?.apply(this, arguments);
    };

    const originalExecuted = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      const result = originalExecuted?.apply(this, arguments);
      this._pixlionPrompt?.onExecuted(message);
      return result;
    };
  },
});
