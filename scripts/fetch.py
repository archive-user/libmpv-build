#!/usr/bin/env python3
"""按 manifest.yaml 拉取并校验所有依赖.

保证:
  - git 依赖 checkout 到锁定的不可变 ref, 并校验 HEAD 一致
  - archive 依赖下载后校验 sha256
  - system/sdk 类型跳过 (由平台工具链提供)
  - 任何校验失败立即退出, 不允许带病构建

用法:
  python scripts/fetch.py --platform android --flavor default
  python scripts/fetch.py --platform darwin --flavor full --cache-dir ./cache
  python scripts/fetch.py --platform ohos --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from configlib import (
    ROOT,
    ConfigError,
    dependencies_for,
    load_manifest,
    resolve_dependency,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


class FetchError(RuntimeError):
    pass


def _run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if check and result.returncode != 0:
        raise FetchError(f"命令失败: {' '.join(cmd)}\n{result.stdout}")
    return result


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, retries: int = 3) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "libmpv-build/1.0"})
            with urllib.request.urlopen(req, timeout=120) as response, dest.open("wb") as out:
                shutil.copyfileobj(response, out)
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if dest.exists():
                dest.unlink()
            if attempt < retries:
                time.sleep(2 * attempt)
    raise FetchError(f"下载失败 {url}: {last_error}")


def _fetch_git(dep: dict[str, Any], target: Path, dry_run: bool) -> dict[str, Any]:
    url = dep.get("url")
    ref = str(dep.get("ref"))
    if not url or not ref:
        raise FetchError(f"{dep['name']}: git 依赖缺少 url 或 ref")

    if dry_run:
        return {"name": dep["name"], "kind": "git", "ref": ref, "action": "would-clone", "url": url}

    if not (target / ".git").exists():
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--no-checkout", url, str(target)])
    else:
        _run(["git", "fetch", "--all", "--tags", "--prune"], cwd=target)

    _run(["git", "checkout", "--force", ref], cwd=target)
    head = _run(["git", "rev-parse", "HEAD"], cwd=target).stdout.strip()

    # 不可变 ref 校验: 若 ref 本身是 commit SHA, HEAD 必须完全一致
    is_sha = len(ref) == 40 and all(c in "0123456789abcdefABCDEF" for c in ref)
    if is_sha and head.lower() != ref.lower():
        raise FetchError(f"{dep['name']}: HEAD 不一致, 期望 {ref}, 实际 {head}")

    return {
        "name": dep["name"],
        "kind": "git",
        "ref": ref,
        "head": head,
        "action": "ready",
        "path": str(target),
    }


def _fetch_archive(dep: dict[str, Any], target: Path, cache_dir: Path, dry_run: bool) -> dict[str, Any]:
    url = dep.get("url")
    if url and "{ref}" in url:
        url = url.replace("{ref}", str(dep.get("ref")))
    expected = dep.get("sha256") or dep.get("archive_sha256")
    if not url or not expected:
        raise FetchError(f"{dep['name']}: archive 依赖缺少 url 或 sha256")

    archive = cache_dir / "archives" / f"{dep['name']}-{dep.get('ref')}-{expected[:12]}"
    if dry_run:
        return {"name": dep["name"], "kind": "archive", "url": url, "sha256": expected, "action": "would-download"}

    if not archive.exists():
        _download(url, archive)

    actual = _sha256_file(archive)
    if actual.lower() != expected.lower():
        archive.unlink(missing_ok=True)
        raise FetchError(
            f"{dep['name']}: sha256 校验失败\n  期望: {expected}\n  实际: {actual}"
        )

    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        if archive.suffix.endswith(".tar.gz") or str(archive).endswith(".tar.gz"):
            shutil.unpack_archive(str(archive), str(target.parent), format="gztar")
            unpacked = target.parent / f"{dep['name']}-{dep.get('ref')}"
            if unpacked.exists() and unpacked != target:
                unpacked.rename(target)
        elif str(archive).endswith((".tar.xz", ".tar.bz2")):
            shutil.unpack_archive(str(archive), str(target.parent))
            for child in target.parent.iterdir():
                if child.is_dir() and child.name.startswith(f"{dep['name']}-") and child != target:
                    child.rename(target)
                    break

    return {
        "name": dep["name"],
        "kind": "archive",
        "sha256": actual,
        "action": "verified",
        "path": str(archive),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="按 manifest 拉取并校验依赖")
    parser.add_argument("--platform", required=True, help="目标平台 (android/darwin/linux/windows/ohos)")
    parser.add_argument("--flavor", default="default", help="功能档位")
    parser.add_argument("--cache-dir", default=str(ROOT / "cache"), help="依赖缓存目录")
    parser.add_argument("--dep", help="仅拉取指定依赖")
    parser.add_argument("--dry-run", action="store_true", help="仅打印计划, 不执行下载")
    args = parser.parse_args()

    cache_dir = Path(args.cache_dir).resolve()
    source_dir = cache_dir / "sources"

    try:
        manifest = load_manifest()
        if args.dep:
            dep = resolve_dependency(manifest, args.dep, args.platform, args.flavor)
            if not dep:
                raise FetchError(f"依赖 {args.dep} 不适用于 {args.platform}/{args.flavor}")
            deps = [dep]
        else:
            deps = dependencies_for(manifest, args.platform, args.flavor)

        report: list[dict[str, Any]] = []
        for dep in deps:
            kind = dep.get("kind")
            name = dep["name"]
            url = dep.get("url") or ""
            if kind in ("sdk", "system") or str(dep.get("ref")) in ("system", "ndk-builtin"):
                result = {"name": name, "kind": kind or "system", "action": "skipped"}
            elif kind == "git":
                result = _fetch_git(dep, source_dir / name, args.dry_run)
            elif kind == "archive":
                result = _fetch_archive(dep, source_dir / name, cache_dir, args.dry_run)
            else:
                raise FetchError(f"{name}: 未知依赖类型 {kind}")
            report.append(result)
            print(f"[{result['action']}] {name} ({result['kind']})", file=sys.stderr)

        print(json.dumps({"platform": args.platform, "flavor": args.flavor, "dependencies": report}, ensure_ascii=False, indent=2))
        return 0
    except (FetchError, ConfigError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
