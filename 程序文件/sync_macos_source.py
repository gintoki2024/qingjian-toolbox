"""Sync the unified cross-platform qingjian package to Mac源码开发/程序文件/qingjian."""
from __future__ import annotations

import shutil
from pathlib import Path

WIN_ROOT = Path(__file__).resolve().parent
MAC_ROOT = WIN_ROOT.parents[1] / "Mac源码开发" / "程序文件"


def sync_macos_tree() -> list[str]:
    src_pkg = WIN_ROOT / "qingjian"
    dst_pkg = MAC_ROOT / "qingjian"
    if not dst_pkg.is_dir():
        raise FileNotFoundError(f"找不到 Mac 目标目录：{dst_pkg}")
    copied: list[str] = []
    for path in sorted(src_pkg.rglob("*.py")):
        rel = path.relative_to(src_pkg)
        if "__pycache__" in rel.parts:
            continue
        # Preserve macOS version string in __init__.py if separate version tracks are maintained.
        if rel == Path("__init__.py"):
            continue
        target = dst_pkg / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(str(rel))
    return copied


if __name__ == "__main__":
    items = sync_macos_tree()
    print(f"Synced {len(items)} cross-platform Python modules to {MAC_ROOT / 'qingjian'}")
