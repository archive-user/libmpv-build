#!/usr/bin/env python3
"""检查上游依赖是否有新提交, 辅助人工升级 manifest.

本项目完全自包含: 构建脚本已内嵌, 依赖版本锁定在 manifest.yaml.
本脚本只做"检查/报告", 不自动改 manifest (升级需人工确认后编辑 manifest.yaml
并重新跑 validate.yml).

用法:
  python scripts/upgrade_check.py                 # 检查所有依赖
  python scripts/upgrade_check.py --dep mpv        # 只检查 mpv
  python scripts/upgrade_check.py --json          # 输出 JSON
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from configlib import load_manifest  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

SHA_RE = __import__("re").compile(r"^[0-9a-fA-F]{40}$")


def head_of(url: str, timeout: int = 40) -> str | None:
    try:
        result = subprocess.run(
            ["git", "ls-remote", url, "HEAD"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    return result.stdout.split()[0] if result.stdout.strip() else None


def check(only: str | None = None) -> list[dict[str, Any]]:
    manifest = load_manifest()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name, dep in manifest.get("dependencies", {}).items():
        if only and name != only:
            continue
        if dep.get("kind") != "git" or not dep.get("url"):
            continue
        url = dep["url"]
        if url in seen:
            continue
        seen.add(url)
        head = head_of(url)
        # 收集该依赖所有平台锁定的 SHA
        locked = sorted({
            str(info.get("ref")) for info in (dep.get("platforms") or {}).values()
            if isinstance(info, dict) and SHA_RE.match(str(info.get("ref", "")))
        })
        rows.append({
            "dependency": name,
            "url": url,
            "upstream_head": head,
            "locked_shas": locked,
            "behind": bool(head and head not in locked),
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="检查上游依赖更新")
    parser.add_argument("--dep", help="只检查指定依赖")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    rows = check(args.dep)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print(f"{'依赖':<24} {'落后':<6} 上游 HEAD")
        print("-" * 70)
        for row in rows:
            mark = "是" if row["behind"] else "否"
            head = (row["upstream_head"] or "N/A")[:12]
            print(f"{row['dependency']:<24} {mark:<6} {head}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
