"""Minimal YAML 1.2 subset reader (stdlib only).

Supports the structures used by capabilities.yaml: nested mappings, sequences,
inline maps/lists, quoted strings, comments, booleans, nulls and numbers.
Not a general YAML parser; raises ValueError on unsupported syntax.
"""

from __future__ import annotations

import re
from typing import Any


def _scalar(text: str) -> Any:
    text = text.strip()
    if not text:
        return None
    if text[0] in "\"'":
        quote = text[0]
        if len(text) < 2 or text[-1] != quote:
            raise ValueError(f"Unterminated quoted string: {text}")
        inner = text[1:-1]
        if quote == '"':
            return inner.replace('\\"', '"').replace('\\\\', '\\').replace('\\n', '\n')
        return inner.replace("''", "'")
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [] if not inner else [_scalar(p) for p in _split_inline(inner)]
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        result: dict[str, Any] = {}
        if inner:
            for part in _split_inline(inner):
                key, sep, value = part.partition(":")
                if not sep:
                    raise ValueError(f"Invalid inline map entry: {part}")
                result[_scalar(key)] = _scalar(value)
        return result
    low = text.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?", text):
        return float(text)
    return text


def _split_inline(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote: str | None = None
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
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _strip_comment(line: str) -> str:
    quote: str | None = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i]
    return line


def loads(text: str) -> dict[str, Any]:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        stripped = _strip_comment(raw).rstrip()
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        if "\t" in stripped[:indent]:
            raise ValueError("Tabs are not allowed for YAML indentation")
        lines.append((indent, stripped.strip()))

    if not lines:
        return {}

    pos = 0

    def parse_block(indent: int, in_sequence: bool = False) -> Any:
        nonlocal pos
        if pos >= len(lines):
            return None
        if lines[pos][0] < indent:
            return None
        container: Any = [] if in_sequence or lines[pos][1].startswith("- ") or lines[pos][1] == "-" else {}
        while pos < len(lines):
            cur_indent, content = lines[pos]
            if cur_indent < indent:
                break
            if cur_indent > indent:
                raise ValueError(f"Unexpected indentation at line {pos + 1}: {content}")
            if isinstance(container, list):
                if not (content.startswith("- ") or content == "-"):
                    break
                remainder = content[2:].strip() if content.startswith("- ") else ""
                pos += 1
                if not remainder:
                    if pos < len(lines) and lines[pos][0] > indent:
                        container.append(parse_block(lines[pos][0]))
                    else:
                        container.append(None)
                elif remainder.startswith(("{", "[")):
                    container.append(_scalar(remainder))
                elif ":" in remainder and not remainder.startswith(("'", '"')):
                    # Inline mapping beginning on the "- " line.
                    key, _, value = remainder.partition(":")
                    entry: dict[str, Any] = {_scalar(key): _scalar(value)}
                    if pos < len(lines) and lines[pos][0] > indent:
                        nested = parse_block(lines[pos][0])
                        if isinstance(nested, dict):
                            entry.update(nested)
                    container.append(entry)
                else:
                    container.append(_scalar(remainder))
            else:
                if content.startswith("- ") or content == "-":
                    break
                key, sep, value = content.partition(":")
                if not sep:
                    raise ValueError(f"Expected 'key: value' at line {pos + 1}: {content}")
                pos += 1
                clean_key = _scalar(key)
                if value.strip():
                    container[clean_key] = _scalar(value)
                elif pos < len(lines) and lines[pos][0] > indent:
                    child_indent = lines[pos][0]
                    child = parse_block(child_indent)
                    container[clean_key] = child
                elif pos < len(lines) and lines[pos][0] == indent and (
                    lines[pos][1].startswith("- ") or lines[pos][1] == "-"
                ):
                    container[clean_key] = parse_block(indent, in_sequence=True)
                else:
                    container[clean_key] = None
        return container

    result = parse_block(lines[0][0])
    if not isinstance(result, dict):
        raise ValueError("Root of capabilities.yaml must be a mapping")
    return result
