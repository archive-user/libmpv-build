#!/usr/bin/env python3
"""按分层目录顺序应用补丁.

补丁查找顺序 (后应用者优先):
  1. patches/common/           跨平台通用补丁
  2. patches/<dependency>/     特定依赖补丁
  3. patches/<platform>/       平台特定补丁

每个目录下的 *.patch 按文件名字典序应用, 保证确定性.

用法:
  python scripts/apply_patches.py --target ./cache/sources/mpv --dep mpv --platform android
  python scripts/apply_patches.py --target ./cache/sources/ffmpeg --dep ffmpeg --platform darwin --check
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from configlib import ROOT

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

PATCH_ROOT = ROOT / "patches"


def _collect(dep: str, platform: str) -> list[Path]:
    candidates = [
        PATCH_ROOT / "common",
        PATCH_ROOT / dep,
        PATCH_ROOT / platform,
        PATCH_ROOT / platform / dep,
    ]
    found: list[Path] = []
    for directory in candidates:
        if directory.is_dir():
            found.extend(sorted(directory.glob("*.patch")))
    return found


def _apply(target: Path, patch: Path, check: bool) -> bool:
    cmd = ["git", "apply", "--check" if check else "--index"]
    if check:
        cmd.append(str(patch))
    else:
        cmd.append(str(patch))
    result = subprocess.run(cmd, cwd=target, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode != 0:
        raise RuntimeError(f"补丁应用失败 {patch.name}:\n{result.stdout}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="按分层目录应用补丁")
    parser.add_argument("--target", required=True, help="源码目录 (git 仓库)")
    parser.add_argument("--dep", required=True, help="依赖名称")
    parser.add_argument("--platform", required=True, help="平台名称")
    parser.add_argument("--check", action="store_true", help="仅检查补丁是否可应用")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not (target / ".git").exists():
        print(f"错误: {target} 不是 git 仓库", file=sys.stderr)
        return 2

    patches = _collect(args.dep, args.platform)
    applied: list[dict[str, Any]] = []
    for patch in patches:
        try:
            _apply(target, patch, args.check)
            applied.append({"patch": str(patch.relative_to(ROOT)), "status": "checked" if args.check else "applied"})
            print(f"[{'check' if args.check else 'apply'}] {patch.name}", file=sys.stderr)
        except RuntimeError as exc:
            print(f"错误: {exc}", file=sys.stderr)
            return 1

    print(json.dumps({"target": str(target), "dep": args.dep, "platform": args.platform, "patches": applied}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
