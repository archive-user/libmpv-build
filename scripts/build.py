#!/usr/bin/env python3
"""统一构建调度入口.

从 platforms.yaml 读取平台配置, 在本项目内嵌的 scripts/build/<platform>/
目录中执行构建命令 (脚本自包含: 自己下载依赖、打补丁、编译), 并把产物收集
到统一目录. 不依赖任何外部项目.

用法:
  python scripts/build.py --platform android --flavor default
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

from configlib import ROOT, ConfigError, default_arch, load_platforms

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def normalize(platform: str, key: str, value: str) -> str:
    """把全局输入值规范化为各平台脚本实际接受的值."""
    if key == "flavor":
        # Android 脚本文件名用 encoders-gpl (带连字符)
        if platform == "android" and value == "encodersgpl":
            return "encoders-gpl"
        # Linux/Windows 不支持 encodersgpl/lgpl, 降级到 full/default
        if platform in ("linux", "windows") and value not in ("default", "full"):
            return "full"
        if platform == "ohos" and value != "default":
            return "default"
    if key == "arch" and value == "auto":
        return default_arch(platform)
    return value


def _resolve_script(template: str, args: argparse.Namespace, platform: str) -> str:
    values = {
        "format": args.format or "libs",
        "os": normalize(platform, "os", args.os or args.platform),
        "arch": normalize(platform, "arch", args.arch or "auto"),
        "variant": args.variant,
        "flavor": normalize(platform, "flavor", args.flavor),
    }
    if platform == "darwin":
        # flake 里 ios 没有 universal 的 libs, 只有 xcframeworks
        # (见 nix/utils/targets/{libs-frameworks,xcframeworks}.nix)
        if values["os"] == "ios" and values["arch"] == "universal" and args.format is None:
            values["format"] = "xcframeworks"
    try:
        return template.format(**values)
    except KeyError as exc:
        raise ConfigError(f"构建脚本模板包含未知占位符: {exc}") from exc


def _collect_outputs(build_root: Path, outputs: list[dict[str, Any]], staging: Path) -> list[Path]:
    collected: list[Path] = []
    for spec in outputs or []:
        base = build_root / spec.get("path", "")
        pattern = spec.get("pattern", "*")
        if not base.exists():
            print(f"警告: 产物路径不存在: {base}", file=sys.stderr)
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
    parser.add_argument("--vendor-dir", help="覆盖构建目录 (兼容旧参数, 默认按 platforms.yaml)")
    parser.add_argument("--staging-dir", default=str(ROOT / ".build-staging"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        platforms = load_platforms().get("platforms", {})
        cfg = platforms.get(args.platform)
        if not cfg:
            raise ConfigError(f"未知平台: {args.platform}")

        build_root = Path(args.vendor_dir).resolve() if args.vendor_dir else (ROOT / cfg["build_root"]).resolve()
        if not build_root.exists():
            raise ConfigError(f"内嵌构建目录不存在: {build_root}")

        command = _resolve_script(cfg.get("build_script", ""), args, args.platform)
        env = os.environ.copy()
        for key, value in (cfg.get("env") or {}).items():
            env[key] = str(value)

        # git checkout 不保留可执行位, 用 bash 显式调用 .sh 避免 Permission denied
        if command.strip().endswith(".sh") and not command.strip().startswith(("bash ", "sh ")):
            command = f"bash {command}"

        work_dir = build_root / cfg.get("entry_dir", "")
        if not work_dir.exists():
            work_dir = build_root

        print(json.dumps({
            "platform": args.platform,
            "build_root": str(build_root),
            "working_dir": str(work_dir),
            "command": command,
            "env": cfg.get("env") or {},
        }, ensure_ascii=False, indent=2), file=sys.stderr)

        if args.dry_run:
            return 0

        result = subprocess.run(command, shell=True, cwd=work_dir, env=env)
        if result.returncode != 0:
            raise ConfigError(f"构建命令失败 (exit {result.returncode}): {command}")

        staging = Path(args.staging_dir).resolve()
        staging.mkdir(parents=True, exist_ok=True)
        files = _collect_outputs(build_root, cfg.get("outputs") or [], staging)
        print(json.dumps({"staging": str(staging), "artifacts": [str(f) for f in files]}, ensure_ascii=False, indent=2))
        return 0
    except ConfigError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
