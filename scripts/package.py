#!/usr/bin/env python3
"""统一产物命名与校验清单生成.

命名规则来自 config/flavors.yaml:
  libmpv-{format}_{version}_{os}-{arch}-{variant}-{flavor}.{ext}

同时生成 manifest.json 记录:
  - 产物文件名与 sha256
  - manifest digest (依赖锁定摘要)
  - 平台/架构/flavor/许可信息

用法:
  python scripts/package.py --format libs --os macos --arch universal \
      --variant video --flavor default --version v0.0.1 --input ./result
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from configlib import ROOT, default_arch, load_flavors, manifest_digest

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _artifact_name(cfg: dict[str, Any], fmt: str, version: str, os_name: str, arch: str, variant: str, flavor: str) -> str:
    template = cfg.get("naming", {}).get("template", "libmpv-{format}_{version}_{os}-{arch}-{variant}-{flavor}.{ext}")
    ext = cfg.get("naming", {}).get("ext_by_format", {}).get(fmt, "tar.gz")
    return template.format(format=fmt, version=version, os=os_name, arch=arch, variant=variant, flavor=flavor, ext=ext)


def main() -> int:
    parser = argparse.ArgumentParser(description="统一产物命名与校验清单生成")
    parser.add_argument("--format", required=True, help="产物格式 (libs/aar/shared/dll/xcframeworks)")
    parser.add_argument("--os", required=True, help="目标系统 (android/ios/macos/linux/windows/ohos)")
    parser.add_argument("--arch", required=True, help="架构 (arm64/amd64/universal/x86_64...; auto 表示用平台默认)")
    parser.add_argument("--platform", help="平台名 (android/darwin/linux/windows/ohos), 用于把 auto 解析成默认架构")
    parser.add_argument("--variant", required=True, help="variant (audio/video)")
    parser.add_argument("--flavor", required=True, help="flavor (default/full/encodersgpl)")
    parser.add_argument("--version", required=True, help="版本号 (vX.Y.Z)")
    parser.add_argument("--input", required=True, help="产物文件或目录")
    parser.add_argument("--output-dir", default=str(ROOT / "artifacts"), help="输出目录")
    args = parser.parse_args()

    src = Path(args.input).resolve()
    if not src.exists():
        print(f"错误: 产物路径不存在: {src}", file=sys.stderr)
        return 2

    cfg = load_flavors()
    arch = args.arch
    if arch == "auto":
        arch = default_arch(args.platform or args.os)
        if arch == "auto":
            print("错误: 无法解析 auto 架构, 请显式指定 --arch 或 --platform", file=sys.stderr)
            return 2
    name = _artifact_name(cfg, args.format, args.version, args.os, arch, args.variant, args.flavor)
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / name

    if src.is_dir():
        # name 已含正确扩展名; 按扩展名选择归档格式, 不做二次后缀拼接
        if name.endswith(".tar.gz"):
            base = str(dest)[:-len(".tar.gz")]
            shutil.make_archive(base, "gztar", src)
            dest = Path(base + ".tar.gz")
        else:
            # .aar / .7z 等: 先打成 zip, 再重命名为目标扩展名
            base = str(dest.with_suffix(""))
            shutil.make_archive(base, "zip", src)
            zip_path = Path(base + ".zip")
            if zip_path != dest:
                zip_path.rename(dest)
    else:
        shutil.copy2(src, dest)

    flavor_cfg = cfg.get("flavors", {}).get(args.flavor, {})
    record = {
        "artifact": dest.name,
        "sha256": _sha256(dest),
        "size": dest.stat().st_size,
        "format": args.format,
        "os": args.os,
        "arch": arch,
        "variant": args.variant,
        "flavor": args.flavor,
        "version": args.version,
        "commercial_use": flavor_cfg.get("commercial_use"),
        "license": flavor_cfg.get("license"),
        "manifest_digest": manifest_digest(),
    }

    sidecar = out_dir / f"{dest.name}.json"
    sidecar.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(record, ensure_ascii=False, indent=2))
    print(f"产物: {dest}", file=sys.stderr)
    print(f"清单: {sidecar}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
