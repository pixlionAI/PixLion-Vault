"""把前端 JS 塞进一个假 ComfyUI 环境，用于离线看节点长什么样（不属于插件本体）。

    D:/AI/ComfyUI-Pro2.3/python/python.exe _ui_preview.py

生成同目录的 _ui_preview.html，三列并排：
  1. 素材库（参考生视频）—— 提示词区已拆走，只剩素材
  2. 素材库（图生 / 首尾帧）—— 音频视频置灰
  3. 提示词节点 —— @ 菜单打开着，能看到缩略图

末尾还有一段自检（拖把手后节点高度是否变化、@ 菜单条目数），结果写进 document.title，
用 `msedge --headless --dump-dom | grep SELFCHECK` 读。
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
JS_BOX = ROOT / "web" / "js" / "pixlion_media_loader.js"
JS_PROMPT = ROOT / "web" / "js" / "pixlion_prompt.js"
OUT_PATH = HERE / "_ui_preview.html"

MODELS = [
    {"id": "i1", "kind": "image", "file": "pixlion_media/a.png", "name": "8e2c880e_camera_01.png",
     "width": 1024, "height": 1024, "role": "first"},
    {"id": "i2", "kind": "image", "file": "pixlion_media/b.png", "name": "ComfyUI_00001_lrzyk.png",
     "width": 832, "height": 1216},
    {"id": "i3", "kind": "image", "file": "pixlion_media/c.png", "name": "ComfyUI_00001_rzqer.png",
     "width": 1344, "height": 768, "role": "last"},
    {"id": "i4", "kind": "image", "file": "pixlion_media/d.png", "name": "ComfyUI_00001_xdudd.png",
     "width": 1024, "height": 1024},
    {"id": "a1", "kind": "audio", "file": "pixlion_media/voice_01.wav", "name": "voice_01.wav",
     "duration": 3.0, "start": 0.5, "end": 2.0, "hasAudio": True},
    {"id": "v1", "kind": "video", "file": "pixlion_media/clip_01.mp4",
     "name": "MiniMax_H3_00001_pitpc.mp4", "duration": 4.02, "start": 0.0, "end": 2.0,
     "hasAudio": True, "keepAudio": True},
]

PROMPT_TEXT = "参考 @图1 的女孩在 @图2 的房间里走动，动作参考 @视频1，环境声用 @视频1原声，音色用 @音频1。"

TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>PixLion 前端预览</title>
<style>
  * { box-sizing: border-box; }
  html, body { margin:0; padding:0; }
  body {
    background:
      radial-gradient(circle at 1px 1px, rgba(255,255,255,.055) 1px, transparent 1px) 0 0/22px 22px,
      #171717;
    color:#d8d8d8; font-family:"Segoe UI","Microsoft YaHei",system-ui,sans-serif;
    padding:24px 0 26px 24px;
  }
  .stage { display:flex; gap:26px; align-items:flex-start; }
  .col { display:flex; flex-direction:column; gap:6px; }
  .cap { font-size:11.5px; color:#7f8b98; padding-left:3px; }
  .cap b { color:#cfe3f7; }
  .node { border-radius:9px; background:#232323;
    border:1px solid rgba(255,255,255,.1); box-shadow:0 18px 50px rgba(0,0,0,.55); }
  .tbar { height:34px; display:flex; align-items:center; gap:7px; padding:0 10px;
    background:linear-gradient(#303030,#2a2a2a); border-bottom:1px solid rgba(0,0,0,.55);
    border-radius:9px 9px 0 0;
    font-size:12px; font-weight:600; color:#eee; }
  .tbar .dot { width:8px; height:8px; border-radius:50%; background:#777; }
  .tbar .sp { flex:1; }
  .tbar .out { display:flex; align-items:center; gap:4px; font-size:10.5px; color:#bbb; font-weight:500; }
  .tbar .out i { width:7px; height:7px; border-radius:50%; background:#5ac36a; display:inline-block; }
  .tbar .out i.b { background:#4a90e2; }
  .host { border-radius:0 0 9px 9px; overflow:hidden; }
  /* 状态对照行：这里的角标要参与正常排版，不能绝对定位 */
  .legend { display:flex; align-items:center; gap:9px; margin-top:20px; padding-left:3px; }
  .legend .cap { padding:0; }
  .legend .pl-role { position:static; }
</style>
</head>
<body>
  <div class="stage">
    <div class="col">
      <div class="cap"><b>素材库 · 参考生视频</b>　提示词区已拆到独立节点</div>
      <div class="node" style="width:500px">
        <div class="tbar"><span class="dot"></span><span>🦁 素材库（上传 / 裁剪）</span>
          <span class="sp"></span><span class="out">素材库 <i></i></span><span class="out">提示词 <i class="b"></i></span></div>
        <div class="host" id="host-ref" style="height:500px"></div>
      </div>
    </div>
    <div class="col">
      <div class="cap"><b>素材库 · 图生 / 首尾帧</b>　音频视频置灰不删</div>
      <div class="node" style="width:500px">
        <div class="tbar"><span class="dot"></span><span>🦁 素材库（上传 / 裁剪）</span>
          <span class="sp"></span><span class="out">素材库 <i></i></span><span class="out">提示词 <i class="b"></i></span></div>
        <div class="host" id="host-img" style="height:500px"></div>
      </div>
    </div>
    <div class="col">
      <div class="cap"><b>提示词 · @ 菜单</b>　缩略图 + 真实标签</div>
      <div class="node" style="width:470px">
        <div class="tbar"><span class="dot"></span><span>🦁 提示词（@素材）</span>
          <span class="sp"></span><span class="out">提示词 <i class="b"></i></span></div>
        <div class="host" id="host-prompt" style="height:280px"></div>
      </div>
    </div>
  </div>

  <div class="legend">
    <span class="cap">首尾帧角标四种状态：</span>
    <span class="pl-role">首帧</span>
    <span class="pl-role last">尾帧</span>
    <span class="pl-role auto">首帧</span>
    <span class="pl-role auto last">尾帧</span>
    <span class="pl-role none">＋<i>首/尾</i></span>
    <span class="cap">（左二＝已指定 · 中二＝自动挑的 · 右一＝未参与，悬停展开「首/尾」）</span>
  </div>

<script>
/* ---------------- 假 ComfyUI 环境 ---------------- */
const extensions = [];

function fakeThumb(path) {
  const m = /[?&]file=([^&]*)/.exec(path);
  const seed = decodeURIComponent(m ? m[1] : "") || "x";
  let h = 0;
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) % 360;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="180" height="135">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="hsl(${h},52%,60%)"/>
      <stop offset="1" stop-color="hsl(${(h + 55) % 360},44%,26%)"/>
    </linearGradient></defs>
    <rect width="180" height="135" fill="url(#g)"/>
    <circle cx="${40 + (h % 70)}" cy="${45 + (h % 40)}" r="26" fill="rgba(255,255,255,.30)"/>
  </svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
}

window.comfyAPI = {
  app: { app: { registerExtension: (ext) => { extensions.push(ext); return ext; } } },
  api: { api: {
    apiURL: (path) => (path.includes("/view?") || path.includes("/thumb?") ? fakeThumb(path) : path),
    fetchApi: async () => ({ status: 200, ok: true, json: async () => ({}) }),
  } },
};
</script>

<script type="module">
/* ---------------- 真实前端代码（各自包一层 IIFE，避免同名常量冲突） ---------------- */
(function () {
__PIXLION_BOX__
})();
(function () {
__PIXLION_PROMPT__
})();

/* ---------------- 挂节点 ---------------- */
const MODELS = __MODELS__;
const PROMPT_TEXT = __PROMPT_TEXT__;
const MEDIA_JSON = JSON.stringify({ version: 1, items: MODELS });

function mount(node, host, offset) {
  node.setDirtyCanvas = () => {};
  node.setSize = (size) => {
    node.size = size;
    // 真 ComfyUI 里节点变高，DOM 面板跟着变高；假环境里手动同步 host 高度才能如实预览
    host.style.height = Math.max(120, size[1] - offset) + "px";
  };
  node.properties = node.properties || {};
  node.addDOMWidget = (name, type, el) => {
    el.style.width = "100%";
    el.style.height = "100%";
    host.appendChild(el);
    return { computeSize: null };
  };
  return node;
}

function buildBox(hostId, mode) {
  const host = document.getElementById(hostId);
  const ext = extensions.find((e) => e.name === "PixLion.H3max");
  if (!ext) { host.textContent = "扩展未注册"; return; }
  function NodeType() {}
  const widgets = [
    { name: "mode", value: mode, options: { values: ["图生 / 首尾帧", "参考生视频"] } },
    { name: "video_max_edge", value: 1280 },
    { name: "append_legend", value: false },
    { name: "prompt", value: "" },
    { name: "media_data", value: MEDIA_JSON },
  ];
  ext.beforeRegisterNodeDef(NodeType, { name: "PixLionMediaBox" }).then(() => {
    const node = mount(new NodeType(), host, 46);
    node.widgets = widgets;
    node.inputs = [{ name: "prompt_text", link: null }];
    node.size = [500, 546];
    node.onNodeCreated();
    // 自检要拿到实例去模拟拖拽缩放
    window.__BOX = window.__BOX || {};
    window.__BOX[mode] = node;
  });
}

function buildPrompt(hostId) {
  const host = document.getElementById(hostId);
  const ext = extensions.find((e) => e.name === "PixLion.H3max.Prompt");
  if (!ext) { host.textContent = "扩展未注册"; return null; }
  function NodeType() {}
  const widgets = [
    { name: "append_legend", value: false },
    { name: "prompt", value: PROMPT_TEXT },
  ];
  // 假的素材库上游，让节点能顺着 media 连线读到素材清单
  const upstream = {
    id: 902,
    widgets: [
      { name: "mode", value: "参考生视频" },
      { name: "media_data", value: MEDIA_JSON },
    ],
  };
  const p = ext.beforeRegisterNodeDef(NodeType, { name: "PixLionPrompt" }).then(() => {
    const node = mount(new NodeType(), host, 40);
    node.widgets = widgets;
    node.inputs = [{ name: "media", link: 7 }];
    node.size = [470, 100];  // 初始给个小数，让 onNodeCreated 用算出来的高度
    node.graph = { links: { 7: { origin_id: 902 } }, getNodeById: (id) => (id === 902 ? upstream : null) };
    node.onNodeCreated();
    return node;
  });
  return p;
}

buildBox("host-ref", "参考生视频");
buildBox("host-img", "图生 / 首尾帧");

/* ---------------- 自检 ---------------- */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const boxNode = await buildPrompt("host-prompt");
  await sleep(260);
  const ui = boxNode._pixlionPrompt;

  // 打开 @ 菜单，看看候选和缩略图
  ui.$ta.focus();
  ui.$ta.value = PROMPT_TEXT + " @";
  ui.$ta.setSelectionRange(ui.$ta.value.length, ui.$ta.value.length);
  ui.updateMention();
  await sleep(80);

  const items = ui.$at.querySelectorAll(".pp-at-item").length;
  const thumbs = ui.$at.querySelectorAll(".pp-thumb img").length;
  const firstTag = ui.$at.querySelector(".pp-at-item b")?.textContent || "";

  // 拖高文本框，看节点是否跟着长
  const before = boxNode.size[1];
  ui.setPromptHeight(240, { save: false });
  const grown = boxNode.size[1];
  ui.setPromptHeight(0, { save: false });
  const back = boxNode.size[1];

  // 素材库那边：提示词区应该默认隐藏
  const refRoot = document.querySelector("#host-ref .pl-root");
  const promptHidden = !!refRoot?.querySelector(".pl-prompt")?.hidden;
  const note = refRoot?.querySelector(".pl-note")?.textContent || "";

  // 首尾帧角标：图生模式每张图都有，其中 2 张是「自动」（虚线空心）
  const hostImg = document.getElementById("host-img");
  const roleTags = hostImg.querySelectorAll(".pl-role").length;
  const roleAuto = hostImg.querySelectorAll(".pl-role.auto").length;

  // 缩放：节点拉高后面板应该跟着长（以前 _uiHeight 写死，底下留一大块空白）
  const imgNode = (window.__BOX || {})["图生 / 首尾帧"];
  const imgUI = imgNode?._pixlionUI;
  const panelBefore = imgUI?._uiHeight || 0;
  imgNode?.setSize([500, 940]);
  imgUI?.syncPanel();
  const panelAfter = imgUI?._uiHeight || 0;
  // 拖大之后，computeSize 交出去的高度必须还是「内容最小高度」，否则节点会被锁死拖不回去
  const minH = Math.round(imgNode?.computeSize?.()?.[1] ?? -1);
  imgNode?.setSize([500, 546]);
  imgUI?.syncPanel();

  window.__SELFCHECK__ = {
    menuItems: items,
    menuThumbs: thumbs,
    firstTag,
    promptGrew: grown - before,
    promptBack: back === before,
    boxPromptHidden: promptHidden,
    boxNote: note.slice(0, 12),
    roleTags,
    roleAuto,
    panelGrew: panelAfter - panelBefore,
    panelBack: (imgUI?._uiHeight || 0) === panelBefore,
    minH,
  };
  document.title = "SELFCHECK " + JSON.stringify(window.__SELFCHECK__);
})();
</script>
</body>
</html>
"""


def main() -> None:
    box_js = JS_BOX.read_text(encoding="utf-8")
    prompt_js = JS_PROMPT.read_text(encoding="utf-8")
    page = (
        TEMPLATE.replace("__PIXLION_BOX__", box_js)
        .replace("__PIXLION_PROMPT__", prompt_js)
        .replace("__MODELS__", json.dumps(MODELS, ensure_ascii=False))
        .replace("__PROMPT_TEXT__", json.dumps(PROMPT_TEXT, ensure_ascii=False))
    )
    OUT_PATH.write_text(page, encoding="utf-8")
    print(f"written {OUT_PATH} ({len(page)} chars, box {len(box_js)} + prompt {len(prompt_js)} chars)")


if __name__ == "__main__":
    main()
