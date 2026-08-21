"""配置加载 —— 优先用 PyYAML；缺失时回退到内置的极简解析器，

覆盖本项目 stacks/ 与 sites/ 所用的 YAML 子集（注释、缩进嵌套、
`key: value`、内联 `{a: b}` 映射、`[a, b]` 列表、引号字符串），
好让零依赖自检也能跑。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def load(path: str | Path) -> dict[str, Any]:
    text = Path(path).read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore
        return yaml.safe_load(text) or {}
    except ModuleNotFoundError:
        return _fallback_parse(text)


# ------------------------------------------------------------------ 回退解析
def _strip_comment(line: str) -> str:
    out, quote = [], None
    for ch in line:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _scalar(tok: str) -> Any:
    tok = tok.strip()
    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in "\"'":
        return tok[1:-1]
    low = tok.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~", ""):
        return None
    try:
        return int(tok)
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        pass
    return tok


def _inline_map(tok: str) -> dict[str, Any]:
    inner = tok.strip()[1:-1].strip()
    result: dict[str, Any] = {}
    if inner:
        for pair in _split_top(inner):
            k, _, v = pair.partition(":")
            result[k.strip()] = _scalar(v)
    return result


def _inline_list(tok: str) -> list[Any]:
    inner = tok.strip()[1:-1].strip()
    return [_scalar(p) for p in _split_top(inner)] if inner else []


def _split_top(s: str) -> list[str]:
    """按顶层逗号切分，忽略引号内的逗号。"""
    parts, buf, quote = [], [], None
    for ch in s:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip() for p in parts]


def _fallback_parse(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip()))
    value, _ = _parse_block(lines, 0, lines[0][0] if lines else 0)
    return value or {}


def _parse_block(lines: list[tuple[int, str]], i: int, indent: int):
    if i >= len(lines):
        return None, i

    # 列表块
    if lines[i][1].startswith("- "):
        result: list[Any] = []
        while i < len(lines) and lines[i][0] == indent and lines[i][1].startswith("- "):
            result.append(_scalar(lines[i][1][2:]))
            i += 1
        return result, i

    # 映射块
    result_map: dict[str, Any] = {}
    while i < len(lines) and lines[i][0] == indent:
        key, _, rest = lines[i][1].partition(":")
        key, rest = key.strip(), rest.strip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                val, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
            result_map[key] = val
        elif rest.startswith("{"):
            result_map[key] = _inline_map(rest)
            i += 1
        elif rest.startswith("["):
            result_map[key] = _inline_list(rest)
            i += 1
        else:
            result_map[key] = _scalar(rest)
            i += 1
    return result_map, i
