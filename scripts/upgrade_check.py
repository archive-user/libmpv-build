#!/usr/bin/env python3
"""检查上游改动并生成升级报告.

两种检查:
  1. vendor: 比较 platforms.yaml 中的 vendor_ref 与仓库 HEAD
  2. deps:   将 manifest 中 pin_status=pending 的 git 引用解析为 commit SHA

用法:
  python scripts/upgrade_check.py --mode vendor
  python scripts/upgrade_check.py --mode deps --pin
  python scripts/upgrade_check.py --mode all --pin
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from configlib import CONFIG_DIR, ROOT, load_manifest, load_platforms

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def _github_head(repo: str, ref: str) -> str | None:
    url = f"https://api.github.com/repos/{repo}/commits/{ref}"
    req = urllib.request.Request(url, headers={"User-Agent": "libmpv-build-upgrade-check", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        return data.get("sha")
    except (urllib.error.URLError, KeyError, json.JSONDecodeError) as exc:
        print(f"警告: 无法查询 {repo}@{ref}: {exc}", file=sys.stderr)
        return None


def _git_ls_remote(url: str, ref: str) -> str | None:
    patterns = [f"refs/heads/{ref}", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}"]
    try:
        result = subprocess.run(
            ["git", "ls-remote", url, *patterns],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        print(f"警告: git ls-remote 失败 {url}: {exc}", file=sys.stderr)
        return None
    shas = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
    return shas[0] if shas else None


def check_vendors() -> list[dict[str, Any]]:
    cfg = load_platforms().get("platforms", {})
    results = []
    for name, spec in cfg.items():
        repo, ref = spec.get("vendor_repo"), spec.get("vendor_ref")
        if not repo or not ref:
            continue
        head = _github_head(repo, "HEAD")
        results.append({
            "platform": name,
            "vendor_repo": repo,
            "pinned_ref": ref,
            "remote_head": head,
            "needs_update": bool(head and head != ref),
        })
    return results


def check_pending_deps(pin: bool) -> list[dict[str, Any]]:
    manifest = load_manifest()
    results = []
    changed = False
    for name, dep in manifest.get("dependencies", {}).items():
        for platform, info in (dep.get("platforms") or {}).items():
            if info.get("pin_status") != "pending":
                continue
            kind = info.get("kind") or dep.get("kind")
            ref = str(info.get("ref"))
            if kind != "git" or ref in ("system", "ndk-builtin"):
                continue
            url = info.get("url") or dep.get("url")
            sha = _git_ls_remote(url, ref) if url else None
            results.append({
                "dependency": name,
                "platform": platform,
                "floating_ref": ref,
                "resolved_sha": sha,
                "resolved": bool(sha),
            })
            if pin and sha:
                info["ref"] = sha
                info.pop("pin_status", None)
                changed = True
    if pin and changed:
        try:
            import yaml  # type: ignore

            path = CONFIG_DIR / "manifest.yaml"
            path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
            print("已更新 manifest.yaml", file=sys.stderr)
        except ImportError:
            print("错误: --pin 需要 PyYAML (pip install pyyaml)", file=sys.stderr)
            return results
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="检查上游改动")
    parser.add_argument("--mode", choices=["vendor", "deps", "all"], default="all")
    parser.add_argument("--pin", action="store_true", help="将已解析的 pending 依赖写回 manifest")
    args = parser.parse_args()

    report: dict[str, Any] = {}
    if args.mode in ("vendor", "all"):
        report["vendors"] = check_vendors()
    if args.mode in ("deps", "all"):
        report["dependencies"] = check_pending_deps(args.pin)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
