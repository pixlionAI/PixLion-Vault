"""验证安装包「解压即可用」：解到干净临时目录 → 真 import → 检查节点/路由/前端资源。

    python dev/_verify_package.py ../PixLion-Packages/PixLion-Vault_v0.3.11.zip

它会：
  1. 把 zip 解到 %TEMP%/pixlion_pkgtest（每次清空重建）；
  2. 用真实 ComfyUI 环境（sys.path 指向整合包）加载解出来的 __init__.py，
     顺带造一个假的 PromptServer 来验证 3 条上传路由能挂上；
  3. 逐个校验：两个节点类、输入输出清单、media 是否可选、WEB_DIRECTORY 与 JS 是否存在；
  4. 把包内文件与项目里的同名文件做 sha256 对比，防止打进旧版本。
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
# 整合包目录换过好几次，按顺序探测第一个存在的
_COMFY_CANDIDATES = [
    r"D:/AI/ComfyUI-Pro2.4/ComfyUI",
    r"D:/AI/ComfyUI-Pro2026/ComfyUI",
    r"D:/AI/ComfyUI-Pro2.3/ComfyUI",
    r"D:/AI/ComfyUI-Pro/ComfyUI",
]
COMFY_ROOT = next((p for p in _COMFY_CANDIDATES if os.path.isdir(p)), _COMFY_CANDIDATES[0])
PKG_NAME = "PixLion-Vault"

ok, fail = [], []


def check(cond, msg):
    (ok if cond else fail).append(msg)
    print(("  OK   " if cond else "  FAIL ") + msg)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) < 2:
        print("用法: python dev/_verify_package.py <安装包.zip>")
        return 2
    zip_path = Path(sys.argv[1]).resolve()
    if not zip_path.is_file():
        print(f"找不到安装包: {zip_path}")
        return 2

    print(f"安装包: {zip_path.name}  ({zip_path.stat().st_size:,d} 字节)")

    # ---------------------------------------------------------------- 解压
    tmp = Path(tempfile.gettempdir()) / "pixlion_pkgtest"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        z.extractall(tmp)
    print(f"\n[1] 解压到 {tmp}")

    check(all(n.startswith(PKG_NAME + "/") for n in names), f"zip 内顶层目录统一为 {PKG_NAME}/")
    pkg_dir = tmp / PKG_NAME
    check(pkg_dir.is_dir(), "解压后是单层插件目录（可直接放进 custom_nodes）")
    for rel in ["__init__.py", "nodes.py", "media_io.py", "prompt_compile.py",
                "requirements.txt", "pyproject.toml", "README.md",
                "web/js/pixlion_media_loader.js", "web/js/pixlion_prompt.js"]:
        check((pkg_dir / rel).is_file(), f"包含 {rel}")

    # ---------------------------------------------------------------- import
    print("\n[2] 在真实 ComfyUI 环境里 import")
    sys.path.insert(0, COMFY_ROOT)
    os.chdir(COMFY_ROOT)

    import server  # noqa: E402
    from aiohttp import web as aio_web  # noqa: E402

    if getattr(server.PromptServer, "instance", None) is None:
        class _FakeServer:
            def __init__(self):
                self.routes = aio_web.RouteTableDef()
        server.PromptServer.instance = _FakeServer()

    spec = importlib.util.spec_from_file_location(
        "pixlion_pkgtest", pkg_dir / "__init__.py", submodule_search_locations=[str(pkg_dir)]
    )
    pkg = importlib.util.module_from_spec(spec)
    sys.modules["pixlion_pkgtest"] = pkg
    spec.loader.exec_module(pkg)

    check(True, "import 成功（无缺失模块 / 无 dev 依赖）")

    # ---------------------------------------------------------------- 节点
    print("\n[3] 节点与 schema")
    maps = pkg.NODE_CLASS_MAPPINGS
    names = pkg.NODE_DISPLAY_NAME_MAPPINGS
    expected_core = {
        "PixLionMediaBox", "PixLionImageLibrary", "PixLionAudioLibrary", "PixLionVideoLibrary",
        "PixLionPrompt", "PixLionMediaRefToVideo", "PixLionImagesToImage",
    }
    removed_h3_libs = {"PixLionVboxAssetLibrary", "PixLionVboxAudioLibrary", "PixLionVboxVideoLibrary"}
    check(expected_core <= set(maps), f"注册了核心素材库节点: {sorted(expected_core)}")
    check(not (removed_h3_libs & set(maps)), "重复的 H3 三库已移除")
    check(all(maps[k] is not None for k in maps), "三个节点类都可实例化引用")
    for k in maps:
        check(k in names, f"有中文显示名: {names.get(k)}")

    box = maps["PixLionMediaBox"]
    prompt_node = maps["PixLionPrompt"]
    ref = maps["PixLionMediaRefToVideo"]
    box_io = getattr(box, "define_schema", lambda: None)()
    prompt_io = getattr(prompt_node, "define_schema", lambda: None)()
    ref_io = getattr(ref, "define_schema", lambda: None)()

    name_of = lambda x: getattr(x, "id", None) or getattr(x, "name", "?")
    box_inputs = [name_of(i) for i in box_io.inputs]
    prompt_inputs = [name_of(i) for i in prompt_io.inputs]
    ref_inputs = [name_of(i) for i in ref_io.inputs]
    ref_optional = [name_of(i) for i in ref_io.inputs if i.optional]
    print(f"    媒体框 inputs : {box_inputs}")
    print(f"    媒体框 outputs: {[name_of(o) for o in box_io.outputs]}")
    print(f"    提示词 inputs : {prompt_inputs}")
    print(f"    提示词 outputs: {[name_of(o) for o in prompt_io.outputs]}")
    print(f"    参考条件 inputs : {ref_inputs}")
    print(f"    参考条件 可选   : {ref_optional}")
    print(f"    参考条件 outputs: {[name_of(o) for o in ref_io.outputs]}")

    check(box_inputs == ["prompt_text", "mode", "video_max_edge", "append_legend", "prompt", "media_data"],
          "素材库输入与前端约定一致（prompt_text 是纯 socket，不占 widgets_values）")
    # prompt_text 用 force_input=True 变成「只有输入口没有 widget」，所以插在最前面
    # 也不会顶掉旧工作流里 mode / prompt 的参数位置
    prompt_text = box_io.inputs[0]
    check(bool(getattr(prompt_text, "force_input", False)),
          "prompt_text 是 force_input（纯 socket，不写进 widgets_values）")
    widget_inputs = [name_of(i) for i in box_io.inputs if not getattr(i, "force_input", False)]
    check(widget_inputs == ["mode", "video_max_edge", "append_legend", "prompt", "media_data"],
          f"真正的 widget 顺序仍是 mode 打头: {widget_inputs}")
    check(name_of(box_io.inputs[1]) == "mode", "widget 第一项是 mode（前端隐藏 widget 后按名取值，顺序不能乱）")
    mode_options = list(getattr(box_io.inputs[1], "options", []) or [])
    check(mode_options == ["图生视频", "首尾帧", "参考生视频"],
          f"mode 选项与前端文案一致: {mode_options}")

    # 提示词节点：吃 media、吐 STRING
    check(prompt_inputs == ["media", "🖼️图片库", "🎵音频库", "🎬视频库", "append_legend", "prompt"],
          f"提示词节点输入: {prompt_inputs}")
    check("media" in [name_of(i) for i in prompt_io.inputs if i.optional],
          "提示词节点的 media 可选（不接也能写纯文本）")
    check(len(prompt_io.outputs) == 1, "提示词节点只有一个输出")

    # 参考条件节点收 prompt（来自提示词节点），必须是 force_input 才不会动 widgets_values
    check({"clip", "media"} <= set(ref_inputs), "生成条件有 clip / media 输入")
    check("prompt" in ref_inputs, "生成条件收 prompt（来自 🦁 提示词 节点）")
    check(bool(getattr(ref_io.inputs[ref_inputs.index("prompt")], "force_input", False)),
          "生成条件的 prompt 是 force_input（不写进 widgets_values）")
    ref_widgets = [name_of(i) for i in ref_io.inputs if not getattr(i, "force_input", False)]
    check("prompt" not in ref_widgets, "生成条件的 prompt 不是 widget（旧工作流参数位置不变）")
    check("media" in ref_optional, "media 是可选输入（没接素材库时给中文报错，不崩）")
    check(len(box_io.outputs) == 2 and len(ref_io.outputs) == 3, "输出数量 2 / 3")

    # ---------------------------------------------------------------- 路由
    print("\n[4] 上传路由")
    routes = [(r.method, r.path) for r in server.PromptServer.instance.routes]
    for path in ["/pixlion/media/upload", "/pixlion/media/thumb", "/pixlion/media/probe"]:
        check(any(p == path for _, p in routes), f"挂载 {path}")

    # ---------------------------------------------------------------- 前端
    print("\n[5] 前端资源")
    web_dir = pkg.WEB_DIRECTORY
    check(bool(web_dir), f"WEB_DIRECTORY = {web_dir}")
    js = (pkg_dir / web_dir.lstrip("./") / "js" / "pixlion_media_loader.js").resolve()
    check(js.is_file(), "WEB_DIRECTORY 下能找到面板 JS")
    if js.is_file():
        src = js.read_text(encoding="utf-8")
        check('name: "PixLion.Vbox"' in src, "扩展名是 PixLion.Vbox")
        check('NODE_CLASS = "PixLionMediaBox"' in src, "前端绑定的节点类名正确")
        check("/pixlion/media/upload" in src, "前端上传地址与后端路由一致")
        check('MODE_I2V = "i2v"' in src and 'MODE_REFERENCE = "reference"' in src,
              "前端有 i2v / keyframes / reference 三个模式常量")
        check('SECTION_ORDER = ["image", "audio", "video"]' in src,
              "分区顺序 图片 → 音频 → 视频")
        check('name === "prompt_text"' in src, "前端监听 prompt_text 的连线变化")
        check("syncPromptSource" in src and "readOnly" in src,
              "外部文本接线时提示词框只读（syncPromptSource）")
        check("pl-grip" in src, "提示词框有整条底边的拖拽把手（不是只有右下角）")
        check("syncLegacyPrompt" in src, "旧工作流的内联提示词才会露出来（syncLegacyPrompt）")
        check("cycleRole" in src and 'role === "first"' in src,
              "图生模式能在缩略图上切换首帧 / 尾帧（cycleRole）")
        check("syncPanel" in src and "_minPanel" in src,
              "面板高度跟随节点缩放（syncPanel + 独立的 _minPanel）")
        check("--kind:#FF6600" in src and "--kind:#0ABAB5" in src and "--kind:#7B61FF" in src,
              "三个「＋」按钮按类型上色（橙 / 蒂芙尼蓝 / 紫）")
        check(".pl-sec .pl-add" in src and "color-mix" in src,
              "按钮配色靠 --kind 变量，且选择器压过 .pl-root button")
        check("background:#4AEC85" in src and "background:#DE942D" in src,
              "首尾帧角标是实心亮底 + 深字（绿首 / 橙尾），不是半透明深条")
        check(".pl-badge { position:absolute; left:4px; bottom:4px" in src,
              "@图N 徽标在左下角，把左上角让给首尾帧角标")
        check(".pl-role.none i" in src and ".pl-img:hover .pl-role.none i" in src,
              "未参与的图常态只显示「＋」，悬停才展开「首/尾」")

    prompt_js = (pkg_dir / web_dir.lstrip("./") / "js" / "pixlion_prompt.js").resolve()
    check(prompt_js.is_file(), "提示词节点 JS 也在包里")
    if prompt_js.is_file():
        psrc = prompt_js.read_text(encoding="utf-8")
        check('name: "PixLion.Vbox.Prompt"' in psrc, "提示词扩展名是 PixLion.Vbox.Prompt")
        check('NODE_CLASS = "PixLionPrompt"' in psrc, "提示词节点绑定的类名正确")
        check("previewHtml" in psrc and "pp-thumb" in psrc, "@ 菜单带缩略图")
        check("/pixlion/media/thumb" in psrc, "视频缩略图走后端抽帧路由")
        check("position:fixed" in psrc, "@ 菜单挂在 body 上，不会被节点边界裁掉")
        check("pickKeyframes" in psrc, "提示词节点也按 role 挑首尾帧（和后端同一套规则）")
        check("pp-chip-th" in psrc and "chipThumb" in psrc,
              "框内引用胶囊带缩略图（图片 / 视频抽帧 / 音频图标）")

    # ---------------------------------------------------------------- 字节一致
    print("\n[6] 包内文件 vs 项目源文件")
    for rel in ["__init__.py", "nodes.py", "media_io.py", "prompt_compile.py",
                "README.md", "CHANGELOG.md", "web/js/pixlion_media_loader.js", "web/js/pixlion_prompt.js"]:
        a = pkg_dir / rel
        b = PROJECT / rel
        check(a.is_file() and b.is_file() and sha256(a) == sha256(b),
              f"{rel} 与项目一致" if a.is_file() and b.is_file() else f"{rel} 缺失")

    # ---------------------------------------------------------------- 结果
    print(f"\n{'='*56}")
    print(f"通过 {len(ok)} 项" + (f"，失败 {len(fail)} 项" if fail else "，全部通过"))
    if fail:
        for f in fail:
            print("  ✗ " + f)
        return 1
    print("安装包可直接解压进 custom_nodes 使用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
