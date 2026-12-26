"""In-app links in notes (spec 50, 07): addresses `[label](fxt:/<period>/<page>?hl=…)`, and the
legacy `period:<id>[#<row-or-page>[/<side>]]` and `pin:` links, which are still read.

Parsing only; no Qt. Links are found in the note text whenever needed (backlinks), so there is
nothing to keep in sync.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urlsplit

# A Markdown inline link whose destination uses one of our schemes. Code spans are removed first.
_LINK = re.compile(r"\[((?:[^\[\]\\]|\\.)*)\]\(\s*(period|pin|fxt):([^)\s]+)\s*\)")
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)


@dataclass(frozen=True)
class NoteLink:
    kind: str              # "period" | "pin" (an address with a point highlight counts as a pin)
    period_id: str | None  # None: a pin without &period= (the note's own period)
    target: str            # row or page id, "" if none
    label: str
    line: str              # the source line, for snippets
    session: str | None = None   # an absolute address to another session's slug


def extract_links(text: str) -> list[NoteLink]:
    out: list[NoteLink] = []
    clean = _CODE.sub(lambda m: " " * len(m.group(0)), text)   # keep offsets: blank out code
    for m in _LINK.finditer(clean):
        kind, rest = m.group(2), m.group(3)
        start = text.rfind("\n", 0, m.start()) + 1
        end = text.find("\n", m.end())
        line = text[start:end if end >= 0 else len(text)].strip()
        if kind == "fxt":
            from .address import AddressError, parse_address
            try:
                a = parse_address("fxt:" + rest)
            except AddressError:
                continue
            h = a.highlights[0] if a.highlights else None
            out.append(NoteLink("pin" if h and h.x else "period", a.period, (h.row if h else a.page) or "",
                                m.group(1), line, a.session))
        elif kind == "period":
            period, _, frag = rest.partition("#")
            out.append(NoteLink("period", unquote(period) or None, frag.split("/", 1)[0], m.group(1), line))
        else:
            parts = urlsplit("x:" + rest)
            period = parse_qs(parts.query).get("period", [None])[0]
            out.append(NoteLink("pin", period, parts.path.split("/", 1)[0], m.group(1), line))
    return out


def period_link(period_id: str, label: str, page: str = "", row: str = "") -> str:
    """Markdown for a link to a period, one of its pages, or a row (highlighted). Relative address."""
    from .address import Address, Highlight
    return f"[{_escape_label(label)}]({Address(period=period_id, page=page or None, highlights=(Highlight(row=row),) if row else ()).format()})"


def _escape_label(label: str) -> str:
    return label.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def pin_link(label: str, row_id: str, side: str, x: str, x2: str | None = None, y: str | None = None,
             period_id: str | None = None) -> str:
    """Markdown for a pin (spec 07): `[label](fxt:/<period>?hl=panel/<row>[:reveal]@<x>[..<x2>][,<y>])`."""
    from .address import Address, Highlight
    if not period_id:
        raise ValueError("a pin needs its period")
    h = Highlight(row=row_id, side="reveal" if side == "reveal" else None, x=x, x2=x2, y=y)
    return f"[{_escape_label(label)}]({Address(period=period_id, highlights=(h,)).format()})"


@dataclass(frozen=True)
class PinTarget:
    row_id: str
    side: str
    x: str
    x2: str | None
    y: str | None
    period_id: str | None


def parse_pin(url: str) -> PinTarget:
    """`pin:...` → its parts (raises ValueError when malformed)."""
    if not url.startswith("pin:"):
        raise ValueError("not a pin")
    parts = urlsplit("x:" + url[4:])
    row, _, side = parts.path.partition("/")
    q = parse_qs(parts.query)
    xs = q.get("x", [""])[0]
    if not row or not xs:
        raise ValueError("a pin needs a row and an x value")
    x, _, x2 = xs.partition("..")
    return PinTarget(row, side or "analysis", x, x2 or None, q.get("y", [None])[0], q.get("period", [None])[0])
