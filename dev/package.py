"""把插件打成可直接安装的 zip。

跟 dev/snapshot.py 的区别：
  * snapshot  = 给自己回滚用的全量存档（含 dev 脚本、截图、工作流副本、MANIFEST）
  * package   = 给别人用的安装包（只有运行时必需文件，解压后是一个干净的插件目录）

    python dev/package.py                 # 自动读 pyproject 版本号
    python dev/package.py 0.2.1           # 手动指定版本

产物：<项目根>/../PixLion-Packages/PixLion-Vault_v<版本>.zip
zip 内顶层目录固定为 PixLion-Vault/，解压进 custom_nodes 即可用。
该目录只保留最新版：每次打包会先把旧的 `PixLion-Vault*` 包移到
`../PixLion_Backup_20261215/old_packages/` 归档。
"""
import os

import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 打包产物单独放一个目录，只保留最新版（旧版自动归档到 backup/old_packages）
DIST = os.path.normpath(os.path.join(ROOT, "..", "PixLion-Packages"))
ARCHIVE = os.path.normpath(os.path.join(ROOT, "..", "PixLion_Backup_20261215", "old_packages"))
PKG_NAME = "PixLion-Vault"

# 运行时必需（相对项目根）
RUNTIME_FILES = [
    "__init__.py",
    "nodes.py",
    "media_io.py",
    "prompt_compile.py",
    "requirements.txt",
    "pyproject.toml",
    "README.md",
    "CHANGELOG.md",
]
RUNTIME_DIRS = ["web", "pixlion_vbox"]
SKIP_SUFFIX = (".pyc", ".pyo", ".map", ".log", ".zip")
SKIP_DIR_NAMES = {"__pycache__", ".git", "node_modules", "dist", ".workbuddy"}

WF_NAME = "高质量minimaxH3官流单采+4k高清直出【媒体加载器版】.json"
# 整合包目录换过好几次，按顺序找，第一个存在的就用
WF_CANDIDATES = [
    rf"D:\AI\ComfyUI-Pro2026\ComfyUI\user\default\workflows\{WF_NAME}",
    rf"D:\AI\ComfyUI-Pro2.3\ComfyUI\user\default\workflows\{WF_NAME}",
    rf"D:\AI\ComfyUI-Pro\ComfyUI\user\default\workflows\{WF_NAME}",
]


def find_workflow():
    for p in WF_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


def read_version():
    pyproject = os.path.join(ROOT, "pyproject.toml")
    with open(pyproject, encoding="utf-8") as f:
        m = re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.M)
    return m.group(1) if m else "0.0.0"


def read_pkg_version():
    """__init__.py 里的 __version__，要和 pyproject 一致。"""
    init = os.path.join(ROOT, "__init__.py")
    try:
        with open(init, encoding="utf-8") as f:
            m = re.search(r'^__version__\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def collect():
    pairs = []
    for rel in RUNTIME_FILES:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            pairs.append((p, rel.replace("\\", "/")))
        else:
            print(f"  ! 缺少必需文件，已跳过: {rel}")
    for d in RUNTIME_DIRS:
        base = os.path.join(ROOT, d)
        if not os.path.isdir(base):
            print(f"  ! 缺少必需目录，已跳过: {d}")
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in SKIP_DIR_NAMES]
            for name in sorted(filenames):
                if name.endswith(SKIP_SUFFIX):
                    continue
                p = os.path.join(dirpath, name)
                rel = os.path.relpath(p, ROOT).replace("\\", "/")
                pairs.append((p, rel))
    return pairs


def check_python(pairs):
    """语法自检：打包前先编译一遍，别把坏文件发出去（内存编译，不落 .pyc）。"""
    bad = []
    for path, rel in pairs:
        if not rel.endswith(".py"):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                compile(f.read(), rel, "exec")
        except (SyntaxError, ValueError) as exc:
            bad.append(f"{rel}: {exc}")
    return bad


MAX_VERSION = "99.99.99"


#: 编号空间上限：v0.0.1 ~ v9.9.99（第一段/第二段一位数，第三段两位数）
MAX_VERSION = (9, 9, 99)


def next_version(version):
    """打包一次 +1，满位往左进：0.3.1 -> 0.3.2 -> ... -> 0.3.99 -> 0.4.0 -> 0.9.99 -> 1.0.0。

    到 v9.9.99 就没有下一个号了，返回 None（再往上要人工决定，不能悄悄滚回 0.0.1）。
    """
    parts = (version.split(".") + ["0", "0"])[:3]
    major, minor, patch = (int(x) for x in parts)

    patch += 1
    if patch > 99:
        patch = 0
        minor += 1
    if minor > 9:
        minor = 0
        major += 1

    if (major, minor, patch) > MAX_VERSION:
        return None
    return f"{major}.{minor}.{patch}"


def archive_old_packages():
    """把目录里已有的旧版 Vault 包（安装包 / 交接包）移到归档目录，保持只留最新版。"""
    if not os.path.isdir(DIST):
        return
    olds = sorted(
        n for n in os.listdir(DIST)
        if n.lower().endswith(".zip") and n.startswith(PKG_NAME)
    )
    if not olds:
        return
    os.makedirs(ARCHIVE, exist_ok=True)
    for name in olds:
        src = os.path.join(DIST, name)
        dst = os.path.join(ARCHIVE, name)
        if os.path.exists(dst):
            base, ext = os.path.splitext(name)
            i = 2
            while os.path.exists(dst):
                dst = os.path.join(ARCHIVE, f"{base}_{i}{ext}")
                i += 1
        shutil.move(src, dst)
    print(f"旧版包已归档（{len(olds)} 个）→ {ARCHIVE}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv          # 只给「这一轮还没交付、要重打」用
    version = args[0] if args else read_version()
    zip_name = f"{PKG_NAME}_v{version}.zip"
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, zip_name)

    # 同版本号的包绝不覆盖：那是唯一能回退的东西，覆盖了等于把历史抹掉。
    # 想重打就先改版本号（pyproject.toml / __init__.py 两处同步）。
    if os.path.exists(out) and not force:
        print(f"包已存在，拒绝覆盖：{out}")
        nxt = next_version(version)
        hint = f"v{nxt}" if nxt else f"已经到上限 v{MAX_VERSION}，没有下一版了"
        print(f"  下一版应该是 {hint}：把 pyproject.toml 和 __init__.py 的版本改成它再打。")
        return 2
    if os.path.exists(out) and force:
        print(f"  ! --force：覆盖同一版本号 {version} 的包（仅限尚未交付时重打）")

    # 版本号两处必须一致，否则装进 ComfyUI 后对不上号
    pkg_version = read_pkg_version()
    if pkg_version and pkg_version != version:
        print(f"版本号不一致：pyproject.toml = {version}，__init__.py = {pkg_version}")
        return 2

    pairs = collect()
    bad = check_python(pairs)
    if bad:
        print("语法检查未通过，已停止打包：")
        for line in bad:
            print("  " + line)
        return 1

    # 目录定位：只保留最新版，先把旧版挪到归档（--force 时连同名旧包一起归档）
    archive_old_packages()

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, rel in pairs:
            z.write(path, f"{PKG_NAME}/{rel}")

    total = sum(os.path.getsize(p) for p, _ in pairs)
    print(f"安装包: {out}")
    print(f"版本 v{version} · {len(pairs)} 个文件 · 未压缩 {total:,d} 字节 · zip {os.path.getsize(out):,d} 字节")
    print("解压后目录：")
    for path, rel in pairs:
        print(f"  {PKG_NAME}/{rel}  ({os.path.getsize(path):,d} B)")

    build_handoff(version, pairs, total)
    return 0


def build_handoff(version, pairs, total):
    """交接包 = 安装包内容 + 接管记录 + 工作流副本，一个文件搬走全部。"""
    note = os.path.join(DIST, "接管记录.md")
    if not os.path.isfile(note):
        print("\n（没有 PixLion-Packages/接管记录.md，跳过交接包）")
        return
    out = os.path.join(DIST, f"PixLion-Vault交接包_v{version}.zip")
    wf = find_workflow()
    extra = [(note, "接管记录.md")]
    if wf:
        extra.append((wf, "workflow/" + os.path.basename(wf)))
    else:
        print("  ! 没找到工作流副本，交接包里只带插件和记录：")
        for c in WF_CANDIDATES:
            print(f"      查过: {c}")

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, rel in pairs:
            z.write(path, f"{PKG_NAME}/{rel}")
        for path, arc in extra:
            z.write(path, arc)

    size = os.path.getsize(out)
    print(f"\n交接包: {out}")
    print(f"  {len(pairs) + len(extra)} 个文件 · zip {size:,d} 字节")
    print("  内容：插件本体 + 接管记录.md" + (" + 工作流副本" if len(extra) > 1 else ""))


if __name__ == "__main__":
    sys.exit(main())
