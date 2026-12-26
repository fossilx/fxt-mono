"""Note text helpers (spec 50): tag extraction. No Qt."""

from __future__ import annotations

import re

_FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.M | re.S)
_INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1", re.S)
_LINK_TARGET = re.compile(r"\]\([^)\s]*\)")
# '#' not preceded by a word char or '#', followed by tag chars; headings ("# x") never match
_TAG = re.compile(r"(?<![\w#&])#([\w][\w/-]*)", re.U)


def _strip_code_and_links(text: str) -> str:
    text = _FENCE.sub(" ", text)
    text = _INLINE_CODE.sub(" ", text)
    return _LINK_TARGET.sub("]", text)


def extract_tags(text: str) -> list[tuple[str, str]]:
    """Tags in note text as (normalized, display) pairs, unique by normalized form, in order.

    Rules: '#' + letters/digits/_/-//, at least one non-digit (so '#1' is not a tag),
    ignored inside code and link targets, case-insensitive.
    """
    seen: dict[str, str] = {}
    for m in _TAG.finditer(_strip_code_and_links(text)):
        display = m.group(1).rstrip("/-")
        if not display or display.replace("_", "").isdigit() or display.isdigit():
            continue
        key = display.lower()
        seen.setdefault(key, display)
    return list(seen.items())
