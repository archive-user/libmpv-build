#!/usr/bin/env python3
"""统一配置加载与校验工具.

优先使用 PyYAML; 未安装时回退到内置的极简 YAML 子集解析器, 以保证
本地 (Windows/PowerShell) 与 GitHub Actions 环境均可零依赖运行.

支持的 YAML 子集: 映射 / 列表 / 行内列表 / 行内映射 / 标量 / 注释.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


class ConfigError(RuntimeError):
    pass


def _strip_comment(line: str) -> str:
    in_single = in_double = False
    for i, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:i]
    return line


def _split_inline(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = None
    for ch in text:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch in "[{":
            depth += 1
            buf.append(ch)
        elif ch in "]}":
            depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())
    return parts


def _parse_scalar(text: str) -> Any:
    text = text.strip()
    if not text:
        return None
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [_parse_scalar(p) for p in _split_inline(inner)] if inner else []
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        out: dict[str, Any] = {}
        if inner:
            for part in _split_inline(inner):
                if ":" in part:
                    k, _, v = part.partition(":")
                    out[str(_parse_scalar(k))] = _parse_scalar(v)
        return out
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    lower = text.lower()
    if lower in ("true", "yes"):
        return True
    if lower in ("false", "no"):
        return False
    if lower in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


class _Line:
    __slots__ = ("indent", "text", "lineno")

    def __init__(self, indent: int, text: str, lineno: int) -> None:
        self.indent = indent
        self.text = text
        self.lineno = lineno


def _preprocess(text: str) -> list[_Line]:
    lines: list[_Line] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append(_Line(indent, stripped.strip(), lineno))
    return lines


def _parse_block(lines: list[_Line], pos: int, indent: int) -> tuple[Any, int]:
    if pos >= len(lines):
        return None, pos
    if lines[pos].text.startswith("- "):
        return _parse_list(lines, pos, indent)
    return _parse_map(lines, pos, indent)


def _parse_map(lines: list[_Line], pos: int, indent: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while pos < len(lines):
        line = lines[pos]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise ConfigError(f"缩进错误 (第 {line.lineno} 行): {line.text}")
        if line.text.startswith("- "):
            break
        if ":" not in line.text:
            raise ConfigError(f"无法解析 (第 {line.lineno} 行): {line.text}")
        key, _, rest = line.text.partition(":")
        key_s = str(_parse_scalar(key))
        rest = rest.strip()
        pos += 1
        if rest:
            result[key_s] = _parse_scalar(rest)
        elif pos < len(lines) and lines[pos].indent > indent:
            child, pos = _parse_block(lines, pos, lines[pos].indent)
            result[key_s] = child
        else:
            result[key_s] = None
    return result, pos


def _parse_list(lines: list[_Line], pos: int, indent: int) -> tuple[list[Any], int]:
    result: list[Any] = []
    while pos < len(lines):
        line = lines[pos]
        if line.indent < indent or not line.text.startswith("- "):
            break
        if line.indent > indent:
            raise ConfigError(f"缩进错误 (第 {line.lineno} 行): {line.text}")
        item_text = line.text[2:].strip()
        pos += 1
        if ":" in item_text and not item_text.startswith(("{", "[")):
            key, _, rest = item_text.partition(":")
            item: dict[str, Any] = {}
            key_s = str(_parse_scalar(key))
            rest = rest.strip()
            if rest:
                item[key_s] = _parse_scalar(rest)
            elif pos < len(lines) and lines[pos].indent > indent:
                child, pos = _parse_block(lines, pos, lines[pos].indent)
                item[key_s] = child
            else:
                item[key_s] = None
            while (
                pos < len(lines)
                and lines[pos].indent == indent + 2
                and not lines[pos].text.startswith("- ")
            ):
                sub = lines[pos]
                sk, _, sr = sub.text.partition(":")
                sr = sr.strip()
                pos += 1
                if sr:
                    item[str(_parse_scalar(sk))] = _parse_scalar(sr)
                elif pos < len(lines) and lines[pos].indent > indent + 2:
                    child, pos = _parse_block(lines, pos, lines[pos].indent)
                    item[str(_parse_scalar(sk))] = child
                else:
                    item[str(_parse_scalar(sk))] = None
            result.append(item)
        else:
            result.append(_parse_scalar(item_text))
    return result, pos


def _parse_fallback(text: str) -> dict[str, Any]:
    lines = _preprocess(text)
    if not lines:
        return {}
    parsed, _ = _parse_block(lines, 0, lines[0].indent)
    if not isinstance(parsed, dict):
        raise ConfigError("配置根节点必须是映射")
    return parsed


def load_yaml(path: Path) -> dict[str, Any]:
    """加载 YAML 文件, 自动处理 PyYAML 是否可用."""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        if not isinstance(data, dict):
            raise ConfigError(f"{path.name} 根节点必须是映射")
        return data
    except ImportError:
        return _parse_fallback(text)


def load_manifest() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "manifest.yaml")


def load_flavors() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "flavors.yaml")


def load_platforms() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "platforms.yaml")


def resolve_dependency(
    manifest: dict[str, Any], name: str, platform: str, flavor: str = "default"
) -> dict[str, Any] | None:
    """解析某依赖在指定平台/档位下的锁定信息."""
    dep = manifest.get("dependencies", {}).get(name)
    if not dep:
        return None
    required = dep.get("flavor_required")
    if required and not flavor_satisfies(flavor, required):
        return None
    platforms = dep.get("platforms", {})
    info = platforms.get(platform)
    if info is None:
        return None
    out = dict(dep)
    out.pop("platforms", None)
    out.update(info if isinstance(info, dict) else {"ref": info})
    out["name"] = name
    out["platform"] = platform
    return out


def flavor_satisfies(flavor: str, required: str) -> bool:
    """flavor 包含关系: default ⊂ full ⊂ encodersgpl."""
    order = ["default", "full", "encodersgpl"]
    if required not in order or flavor not in order:
        return flavor == required
    if required == "encodersgpl":
        return flavor == "encodersgpl"
    if required == "full":
        return flavor in ("full", "encodersgpl")
    return True


def dependencies_for(
    manifest: dict[str, Any], platform: str, flavor: str = "default"
) -> list[dict[str, Any]]:
    result = []
    for name in manifest.get("dependencies", {}):
        resolved = resolve_dependency(manifest, name, platform, flavor)
        if resolved:
            result.append(resolved)
    return result


def supported_matrix(flavors_cfg: dict[str, Any], platform: str) -> dict[str, Any]:
    return flavors_cfg.get("support_matrix", {}).get(platform, {})


def validate_manifest(manifest: dict[str, Any]) -> tuple[list[str], list[str]]:
    """校验 manifest 策略. 返回 (errors, warnings).

    pin_status: pending 的条目是历史技术债, 仅告警不阻塞构建;
    kind: system 的条目由平台 SDK 提供, 无需锁定.
    """
    errors: list[str] = []
    warnings: list[str] = []
    policy = manifest.get("policy", {})
    deps = manifest.get("dependencies", {})
    floating = {"master", "main", "latest", "stable", "develop"}
    for name, dep in deps.items():
        for platform, info in (dep.get("platforms") or {}).items():
            if not isinstance(info, dict):
                errors.append(f"{name}/{platform}: 平台配置必须是映射")
                continue
            kind = info.get("kind") or dep.get("kind")
            if kind == "system" or str(info.get("ref")) == "system":
                continue
            ref = info.get("ref")
            pending = info.get("pin_status") == "pending"
            if pending:
                warnings.append(
                    f"{name}/{platform}: 浮动引用 ref='{ref}' 尚未锁定 (pin_status: pending)"
                )
            if policy.get("immutable_ref_required") and not ref:
                errors.append(f"{name}/{platform}: 缺少不可变 ref")
                continue
            if kind == "archive" and policy.get("checksum_required") and not pending:
                if not info.get("sha256") and not info.get("archive_sha256"):
                    errors.append(f"{name}/{platform}: archive 类型缺少 sha256")
            if kind == "git" and policy.get("immutable_ref_required") and not pending:
                if str(ref) in floating:
                    errors.append(
                        f"{name}/{platform}: ref='{ref}' 是浮动引用, 违反 immutable_ref_required"
                    )
    return errors, warnings


def digest(obj: Any) -> str:
    # PyYAML 会把裸日期解析为 datetime.date, default=str 保证可序列化
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def manifest_digest() -> str:
    return digest(load_manifest())


def main() -> int:
    parser = argparse.ArgumentParser(description="统一配置加载与校验")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate", help="校验 manifest 策略")

    p_deps = sub.add_parser("deps", help="列出指定平台的依赖")
    p_deps.add_argument("--platform", required=True)
    p_deps.add_argument("--flavor", default="default")

    p_resolve = sub.add_parser("resolve", help="解析单个依赖")
    p_resolve.add_argument("name")
    p_resolve.add_argument("--platform", required=True)
    p_resolve.add_argument("--flavor", default="default")

    p_matrix = sub.add_parser("matrix", help="输出 GitHub Actions 构建矩阵")
    p_matrix.add_argument("--platform", required=True)

    sub.add_parser("platforms", help="列出所有平台")
    sub.add_parser("digest", help="输出 manifest 的 sha256 摘要")

    args = parser.parse_args()

    try:
        if args.cmd == "validate":
            errors, warnings = validate_manifest(load_manifest())
            for warning in warnings:
                print(f"警告: {warning}", file=sys.stderr)
            if errors:
                print("校验失败:", file=sys.stderr)
                for e in errors:
                    print(f"  - {e}", file=sys.stderr)
                return 1
            print("manifest 校验通过")
        elif args.cmd == "deps":
            print(json.dumps(dependencies_for(load_manifest(), args.platform, args.flavor), ensure_ascii=False, indent=2))
        elif args.cmd == "resolve":
            found = resolve_dependency(load_manifest(), args.name, args.platform, args.flavor)
            if not found:
                print(f"未找到 {args.name} @ {args.platform} / {args.flavor}", file=sys.stderr)
                return 2
            print(json.dumps(found, ensure_ascii=False, indent=2))
        elif args.cmd == "matrix":
            cfg = load_flavors()
            matrix = supported_matrix(cfg, args.platform)
            print(json.dumps(matrix, ensure_ascii=False, indent=2))
        elif args.cmd == "platforms":
            print(json.dumps(list(load_platforms().get("platforms", {})), ensure_ascii=False, indent=2))
        elif args.cmd == "digest":
            print(manifest_digest())
        return 0
    except ConfigError as exc:
        print(f"配置错误: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
