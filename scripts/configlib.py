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
    __slots__ = ("indent", "text", "lineno", "raw")

    def __init__(self, indent: int, text: str, lineno: int, raw: str = "") -> None:
        self.indent = indent
        self.text = text
        self.lineno = lineno
        self.raw = raw


def _preprocess(text: str) -> list[_Line]:
    lines: list[_Line] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append(_Line(indent, stripped.strip(), lineno, stripped))
    return lines


_BLOCK_SCALAR_RE = re.compile(r"^[|>][+-]?$")


def _parse_block_scalar(lines: list[_Line], pos: int, indent: int, style: str) -> tuple[str, int]:
    """解析 YAML 块标量 (| |- |+ > >-), 返回 (文本, 新位置).

    注意: 注释剥离发生在预处理阶段, 块内的 '#' 也会被当作注释去掉.
    """
    folded = style[0] == ">"
    chomp = style[1:] if len(style) > 1 else ""
    block: list[_Line] = []
    while pos < len(lines) and lines[pos].indent > indent:
        block.append(lines[pos])
        pos += 1
    if not block:
        return "", pos

    base = min(item.indent for item in block)
    texts: list[str] = []
    for item in block:
        raw = item.raw
        if raw.startswith(" " * base):
            raw = raw[base:]
        else:
            raw = raw.lstrip()
        texts.append(raw.rstrip())

    if folded:
        # 折叠样式: 同一段内的换行折叠为空格, 空行保留为换行
        value = ""
        for text in texts:
            if not text:
                value += "\n"
            elif value and not value.endswith("\n"):
                value += " " + text
            else:
                value += text
    else:
        value = "\n".join(texts)

    if chomp == "-":
        value = value.rstrip("\n")
    elif chomp == "+":
        value += "\n"
    else:
        value = value.rstrip("\n")
        if value:
            value += "\n"
    return value, pos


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
        if _BLOCK_SCALAR_RE.match(rest):
            result[key_s], pos = _parse_block_scalar(lines, pos, indent, rest)
        elif rest:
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
            if _BLOCK_SCALAR_RE.match(rest):
                item[key_s], pos = _parse_block_scalar(lines, pos, indent, rest)
            elif rest:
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


# 各平台/系统的默认架构 (workflow 的 arch 输入为 auto 时使用)
DEFAULT_ARCH: dict[str, str] = {
    "android": "arm64",
    "darwin": "universal",
    "linux": "x86_64",
    "windows": "x86_64",
    "ohos": "arm64",
    "macos": "universal",
    "ios": "arm64",
    "iossimulator": "arm64",
}


def default_arch(platform: str) -> str:
    return DEFAULT_ARCH.get(platform, "auto")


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


def _script_exists(build_root: Path, entry: str, token: str) -> bool:
    """判断 build_script 里引用的 .sh 是否真实存在.

    - 带模板占位符 (如 bundle_{flavor}.sh) 时按 glob 匹配;
    - 形如 ../build.sh 的相对路径, 在 build_root / entry_dir / build_root 三处找.
    """
    if "{" in token:
        pattern = re.sub(r"\{[^}]*\}", "*", token)
        bases = [build_root] + ([build_root / entry] if entry else [])
        return any(any(base.glob(pattern)) for base in bases)

    candidates = [
        build_root / token,
        (build_root / entry / token) if entry else None,
        build_root / Path(token).name,
    ]
    return any(c is not None and c.is_file() for c in candidates)


def validate_platforms(platforms: dict[str, Any], root: Path = ROOT) -> tuple[list[str], list[str]]:
    """校验 platforms.yaml 的结构, 以及其中引用的本地路径/脚本是否真实存在.

    这一层校验的意义: platforms.yaml 一旦出现 YAML 语法错误或引用了不存在的
    内嵌脚本, 只能在 CI 里以"命令找不到"的形式暴露, 排查成本高.
    """
    errors: list[str] = []
    warnings: list[str] = []
    table = platforms.get("platforms")
    if not isinstance(table, dict) or not table:
        errors.append("platforms.yaml: 缺少 platforms 映射")
        return errors, warnings

    for name, cfg in table.items():
        if not isinstance(cfg, dict):
            errors.append(f"platforms/{name}: 平台配置必须是映射")
            continue
        for key in ("description", "build_root", "build_script"):
            if not cfg.get(key):
                errors.append(f"platforms/{name}: 缺少必填项 {key}")
        if not cfg.get("runner"):
            warnings.append(f"platforms/{name}: 未指定 runner")

        build_root = root / str(cfg.get("build_root") or "")
        if not build_root.is_dir():
            errors.append(f"platforms/{name}: build_root 不存在: {build_root}")
            continue

        entry = str(cfg.get("entry_dir") or "")
        provisioned = {str(p) for p in (cfg.get("provisioned_dirs") or [])}
        if entry and entry not in provisioned and not (build_root / entry).is_dir():
            errors.append(f"platforms/{name}: entry_dir 不存在: {build_root / entry}")

        for script in str(cfg.get("build_script") or "").split():
            if not script.endswith(".sh"):
                continue
            if not _script_exists(build_root, entry, script):
                errors.append(f"platforms/{name}: 构建脚本不存在: {script}")

        toolchain = cfg.get("toolchain")
        if toolchain is not None and not isinstance(toolchain, dict):
            errors.append(f"platforms/{name}: toolchain 必须是映射")

        outputs = cfg.get("outputs")
        if outputs is not None:
            if not isinstance(outputs, list):
                errors.append(f"platforms/{name}: outputs 必须是列表")
            else:
                for spec in outputs:
                    if not isinstance(spec, dict) or not spec.get("path"):
                        errors.append(f"platforms/{name}: outputs 条目缺少 path")
                    elif not spec.get("format"):
                        warnings.append(f"platforms/{name}: outputs 条目缺少 format")

    return errors, warnings


def validate_flavors(
    flavors: dict[str, Any], platforms: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """校验 flavors.yaml, 并检查 support_matrix 与 platforms.yaml 是否一致."""
    errors: list[str] = []
    warnings: list[str] = []

    defined = set(flavors.get("flavors", {}) or {})
    variants = set(flavors.get("variants", {}) or {})
    known_platforms = set((platforms.get("platforms") or {}).keys())

    for platform, matrix in (flavors.get("support_matrix") or {}).items():
        if platform not in known_platforms:
            errors.append(f"support_matrix/{platform}: platforms.yaml 中没有该平台")
        if not isinstance(matrix, dict):
            errors.append(f"support_matrix/{platform}: 必须是映射")
            continue
        for flavor in matrix.get("flavors", []) or []:
            if flavor not in defined:
                errors.append(f"support_matrix/{platform}: 未定义的 flavor '{flavor}'")
        for variant in matrix.get("variants", []) or []:
            if variant not in variants:
                errors.append(f"support_matrix/{platform}: 未定义的 variant '{variant}'")

    return errors, warnings


def digest(obj: Any) -> str:
    # PyYAML 会把裸日期解析为 datetime.date, default=str 保证可序列化
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def manifest_digest() -> str:
    return digest(load_manifest())


def _normalize_types(obj: Any) -> Any:
    """把 PyYAML 解析出的日期等非 JSON 类型转成字符串, 便于与内置解析器比对."""
    import datetime

    if isinstance(obj, dict):
        return {k: _normalize_types(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize_types(v) for v in obj]
    if isinstance(obj, (datetime.date, datetime.datetime)):
        return str(obj)
    return obj


def selftest() -> list[str]:
    """用内置解析器与 PyYAML 交叉校验所有配置文件.

    CI 未安装 PyYAML 时会走内置解析器, 因此两者必须得到一致结果;
    该检查可以在提交前就发现"本地 PyYAML 能解析、CI 内置解析器不行"的问题.
    """
    errors: list[str] = []
    try:
        import yaml  # type: ignore
    except ImportError:
        return ["未安装 PyYAML, 无法交叉校验 (CI 会走内置解析器)"]

    for name in ("manifest.yaml", "flavors.yaml", "platforms.yaml"):
        path = CONFIG_DIR / name
        text = path.read_text(encoding="utf-8")
        try:
            fallback = _parse_fallback(text)
        except ConfigError as exc:
            errors.append(f"{name}: 内置解析器失败: {exc}")
            continue
        reference = yaml.safe_load(text)
        if _normalize_types(fallback) != _normalize_types(reference):
            errors.append(f"{name}: 内置解析器结果与 PyYAML 不一致")
    return errors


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
            platforms_cfg = load_platforms()
            flavors_cfg = load_flavors()
            errors, warnings = validate_manifest(load_manifest())
            plat_errors, plat_warnings = validate_platforms(platforms_cfg)
            flav_errors, flav_warnings = validate_flavors(flavors_cfg, platforms_cfg)
            errors = errors + plat_errors + flav_errors + selftest()
            warnings = warnings + plat_warnings + flav_warnings
            for warning in warnings:
                print(f"警告: {warning}", file=sys.stderr)
            if errors:
                print("校验失败:", file=sys.stderr)
                for e in errors:
                    print(f"  - {e}", file=sys.stderr)
                return 1
            print("manifest / platforms / flavors 校验通过")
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
