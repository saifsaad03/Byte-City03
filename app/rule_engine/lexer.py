from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedStrings:
    """Text with double-quoted literals replaced by placeholders __STR_i__."""

    masked_text: str
    literals: list[str]


_QUOTE_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')


def extract_quoted_strings(text: str) -> ExtractedStrings:
    """Replace double-quoted strings with __STR_0__, __STR_1__, ... preserving exact contents."""
    literals: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        raw = match.group(1)
        unescaped = raw.replace('\\"', '"').replace("\\\\", "\\")
        idx = len(literals)
        literals.append(unescaped)
        return f"__STR_{idx}__"

    masked = _QUOTE_RE.sub(_repl, text)
    return ExtractedStrings(masked_text=masked, literals=literals)


def restore_string(token: str, literals: list[str]) -> str | None:
    """If token is __STR_i__, return the original string literal."""
    m = re.fullmatch(r"__STR_(\d+)__", token.strip())
    if not m:
        return None
    idx = int(m.group(1))
    if 0 <= idx < len(literals):
        return literals[idx]
    return None
