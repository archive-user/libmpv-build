#!/usr/bin/env python3
"""统一构建调度入口.

从 platforms.yaml 读取平台配置, 在锁定的 vendor 目录中执行构建命令,
并把产物复制到一个统一位置供 package.py 归档.

用法:
  python scripts/build.py --platform android --flavor default --arch arm64-v8a
  python scripts/build.py --platform darwin --flavor full --os macos --arch universal --format libs
  python scripts/build.py --platform ohos --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from configlib import ROOT, ConfigError, load_platforms

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def _resolve_script(template: str, args: argparse.Namespace) -> str:
    values = {
        "format": args.format or "libs",
        "os": args.os or args.platform,
        "arch": args.arch or "auto",
        "variant": args.variant,
        "flavor": args.flavor,
    }
    try:
        return template.format(**values)
    except KeyError as exc:
        raise ConfigError(f"构建脚本模板包含未知占位符: {exc}") from exc


def _collect_outputs(vendor_dir: Path, outputs: list[dict[str, Any]], staging: Path) -> list[Path]:
    collected: list[Path] = []
    for spec in outputs or []:
        base = vendor_dir / spec.get("path", "")
        pattern = spec.get("pattern", "*")
        if not base.exists():
            continue
        for item in base.glob(pattern):
            if item.is_file():
                dest = staging / item.name
                shutil.copy2(item, dest)
                collected.append(dest)
    return collected


def main() -> int:
    parser = argparse.ArgumentParser(description="统一构建调度")
    parser.add_argument("--platform", required=True)
    parser.add_argument("--variant", default="video")
    parser.add_argument("--flavor", default="default")
    parser.add_argument("--arch", default="auto")
    parser.add_argument("--os", help="目标系统 (darwin 平台需要)")
    parser.add_argument("--format", help="产物格式 (darwin 平台需要)")
    parser.add_argument("--vendor-dir", help="覆盖 vendor 目录 (默认按 platforms.yaml)")
    parser.add_argument("--staging-dir", default=str(ROOT / ".build-staging"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        platforms = load_platforms().get("platforms", {})
        cfg = platforms.get(args.platform)
        if not cfg:
            raise ConfigError(f"未知平台: {args.platform}")

        vendor_dir = Path(args.vendor_dir).resolve() if args.vendor_dir else (ROOT / cfg["vendor"]).resolve()
        if not vendor_dir.exists():
            raise ConfigError(f"vendor 目录不存在: {vendor_dir}\n请先 checkout {cfg.get('vendor_repo')} @ {cfg.get('vendor_ref')}")

        command = _resolve_script(cfg.get("build_script", ""), args)
        env = os.environ.copy()
        for key, value in (cfg.get("env") or {}).items():
            env[key] = str(value)

        print(json.dumps({
            "platform": args.platform,
            "vendor": str(vendor_dir),
            "command": command,
            "env_keys": sorted((cfg.get("env") or {}).keys()),
        }, ensure_ascii=False, indent=2), file=sys.stderr)

        if args.dry_run:
            return 0

        result = subprocess.run(command, shell=True, cwd=vendor_dir, env=env)
        if result.returncode != 0:
            raise ConfigError(f"构建命令失败 (exit {result.returncode}): {command}")

        staging = Path(args.staging_dir).resolve()
        staging.mkdir(parents=True, exist_ok=True)
        files = _collect_outputs(vendor_dir, cfg.get("outputs") or [], staging)
        print(json.dumps({"staging": str(staging), "artifacts": [str(f) for f in files]}, ensure_ascii=False, indent=2))
        return 0
    except ConfigError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
