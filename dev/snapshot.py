"""把插件当前状态打成带日期的快照 zip。

    python dev/snapshot.py            # 自动用当前时间命名
    python dev/snapshot.py v1         # 指定标签

产物：<项目根>/.workbuddy/archive/PixLion-Vault_<日期_时间>[_标签].zip
内容是「可运行的最小集」：源码 + web + README + dev 脚本 + 工作流副本 + 一份 MANIFEST。
不含 __pycache__、不含 input 下的素材（素材体积大且可重新生成）。
"""
import hashlib
import os
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE = os.path.join(ROOT, ".workbuddy", "archive")

# 需要进快照的文件 / 目录（相对 ROOT）
INCLUDE_FILES = [
    "__init__.py",
    "nodes.py",
    "media_io.py",
    "prompt_compile.py",
    "README.md",
    "DEVELOPMENT.md",
    "CHANGELOG.md",
    "pyproject.toml",
    "requirements.txt",
    os.path.join(".workbuddy", "memory", "MEMORY.md"),
]
INCLUDE_DIRS = ["web", "dev", "pixlion_pro_h3"]
EXCLUDE_DIR_NAMES = {"__pycache__", ".git", "node_modules"}

# 额外带一份工作流副本进来，方便脱离 ComfyUI 目录也能还原现场
# 整合包目录换过好几次，按顺序探测第一个存在的
_WF_NAME = "高质量minimaxH3官流单采+4k高清直出【媒体加载器版】.json"
_WF_CANDIDATES = [
    os.path.join(root, "user", "default", "workflows", _WF_NAME)
    for root in (
        r"D:\AI\ComfyUI-Pro2.3\ComfyUI",
        r"D:\AI\ComfyUI-Pro2026\ComfyUI",
        r"D:\AI\ComfyUI-Pro\ComfyUI",
    )
]
WORKFLOW = next((p for p in _WF_CANDIDATES if os.path.isfile(p)), _WF_CANDIDATES[0])


def sha256(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def collect():
    """返回 [(绝对路径, zip 内相对路径)]。"""
    pairs = []
    for rel in INCLUDE_FILES:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            pairs.append((p, rel.replace("\\", "/")))
    for d in INCLUDE_DIRS:
        base = os.path.join(ROOT, d)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in EXCLUDE_DIR_NAMES]
            for name in sorted(filenames):
                if name.endswith((".pyc", ".pyo")):
                    continue
                p = os.path.join(dirpath, name)
                rel = os.path.relpath(p, ROOT).replace("\\", "/")
                pairs.append((p, rel))
    if os.path.isfile(WORKFLOW):
        pairs.append((WORKFLOW, "workflow/" + os.path.basename(WORKFLOW)))
    return pairs


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else ""
    stamp = time.strftime("%Y-%m-%d_%H%M")
    name = f"PixLion-Vault_{stamp}" + (f"_{tag}" if tag else "") + ".zip"
    os.makedirs(ARCHIVE, exist_ok=True)
    out = os.path.join(ARCHIVE, name)

    pairs = collect()
    lines = [
        "PixLion-Vault 快照",
        f"时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"标签: {tag or '-'}",
        "节点: PixLionMediaBox（🦁 媒体框）/ PixLionMediaRefToVideo（🦁 H3 参考条件）",
        f"文件数: {len(pairs)}",
        "",
        f"{'sha256':<16}  {'bytes':>9}  路径",
        "-" * 78,
    ]
    total = 0
    for path, rel in pairs:
        size = os.path.getsize(path)
        total += size
        lines.append(f"{sha256(path)[:16]}  {size:>9,d}  {rel}")

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, rel in pairs:
            z.write(path, rel)
        z.writestr("MANIFEST.txt", "\n".join(lines) + "\n")

    print(f"快照: {out}")
    print(f"文件 {len(pairs)} 个，未压缩合计 {total:,d} 字节，zip {os.path.getsize(out):,d} 字节")
    for path, rel in pairs:
        print(f"  {os.path.getsize(path):>9,d}  {rel}")


if __name__ == "__main__":
    main()
