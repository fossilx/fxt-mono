"""Addresses (spec 07): `fxt://<session>/<period>/<page>?hl=<target>`, relative `fxt:/...`, and the
legacy `period:` / `pin:` links. Parsing and formatting only; no Qt, no session knowledge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from urllib.parse import parse_qs, quote, unquote, urlsplit

SLUG_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?$")
MARKER_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_ID = r"[a-z0-9][a-z0-9_-]*"
# panel/<row>[:<side>][/<marker> | @<t>[..<t2>][,<price>]]
_TARGET = re.compile(rf"^panel/(?P<row>{_ID})(?::(?P<side>analysis|reveal))?"
                     rf"(?:/(?P<marker>{_ID})|@(?P<x>[^.,@/]+)(?:\.\.(?P<x2>[^,@/]+))?(?:,(?P<y>[^,@/]+))?)?$")
_SAFE = ":-._~"


class AddressError(ValueError):
    pass


@dataclass(frozen=True)
class Highlight:
    row: str
    side: str | None = None          # "analysis" | "reveal" | None (the page decides)
    marker: str | None = None
    x: str | None = None             # ISO UTC time (as written)
    x2: str | None = None
    y: str | None = None             # price, as written

    def format(self) -> str:
        out = f"panel/{self.row}" + (f":{self.side}" if self.side else "")
        if self.marker:
            return out + "/" + self.marker
        if self.x:
            out += "@" + quote(self.x, safe=_SAFE)
            if self.x2:
                out += ".." + quote(self.x2, safe=_SAFE)
            if self.y:
                out += "," + quote(self.y, safe=_SAFE)
        return out

    def as_dict(self) -> dict:
        return {"row": self.row, "side": self.side, "marker": self.marker, "x": self.x, "x2": self.x2, "y": self.y}


def parse_highlight(text: str) -> Highlight:
    m = _TARGET.match(unquote(text.strip()))
    if not m:
        raise AddressError(f"not a highlight target: '{text}'")
    if m["x2"] and not m["x"]:
        raise AddressError(f"a range needs a start: '{text}'")
    return Highlight(row=m["row"], side=m["side"], marker=m["marker"], x=m["x"], x2=m["x2"], y=m["y"])


@dataclass(frozen=True)
class Address:
    session: str | None = None       # slug; None = relative (the open session)
    period: str | None = None
    page: str | None = None
    highlights: tuple[Highlight, ...] = field(default_factory=tuple)

    @property
    def relative(self) -> bool:
        return self.session is None

    def format(self, session: str | None = None) -> str:
        """Absolute when a session slug is known (own or given), else relative."""
        slug = session or self.session
        path = "/".join(p for p in (self.period, self.page) if p)
        head = f"fxt://{slug}" + ("/" + path if path else "") if slug else f"fxt:/{path}"
        query = "&".join("hl=" + h.format() for h in self.highlights)
        return head + ("?" + query if query else "")

    def relative_form(self) -> str:
        return replace(self, session=None).format()

    def with_highlights(self, hls: list[Highlight] | tuple[Highlight, ...]) -> "Address":
        return replace(self, highlights=tuple(hls))


def parse_address(text: str) -> Address:
    """`fxt://slug/period/page?hl=…`, `fxt:/period/page?hl=…`, or the short `slug/period/page`."""
    raw = text.strip()
    if not raw:
        raise AddressError("empty address")
    if raw.startswith("fxt://"):
        rest, session = raw[6:], True
    elif raw.startswith("fxt:"):
        rest, session = raw[4:].lstrip("/"), False
    elif "://" in raw or raw.startswith(("period:", "pin:")):
        raise AddressError(f"not an fxt address: '{raw}'")
    else:
        rest, session = raw, True                   # typed without the scheme
    path, _, query = rest.partition("?")
    parts = [unquote(p) for p in path.split("/") if p]
    slug = None
    if session:
        if not parts:
            raise AddressError("the address needs a session")
        slug = parts.pop(0)
        if not SLUG_PATTERN.match(slug):
            raise AddressError(f"'{slug}' isn't a valid session name")
    if len(parts) > 2:
        raise AddressError("too many parts: an address is session/period/page")
    period = parts[0] if parts else None
    page = parts[1] if len(parts) > 1 else None
    hls = tuple(parse_highlight(v) for v in parse_qs(query, keep_blank_values=False).get("hl", []))
    if hls and not period:
        raise AddressError("highlights need a period")
    return Address(session=slug, period=period, page=page, highlights=hls)


def from_legacy(url: str, context_period: str | None = None) -> Address:
    """`period:` and `pin:` links (spec 50) as relative addresses."""
    if url.startswith("period:"):
        period, _, frag = url[7:].partition("#")
        period = unquote(period)
        if not period:
            raise AddressError("a period link needs a period")
        target, _, side = frag.partition("/")
        if not target:
            return Address(period=period)
        # the fragment may be a page or a row; the resolver decides (row ids and page ids share a namespace)
        return Address(period=period, highlights=(Highlight(row=target, side=side or None),))
    if url.startswith("pin:"):
        parts = urlsplit("x:" + url[4:])
        row, _, side = parts.path.partition("/")
        q = parse_qs(parts.query)
        xs = q.get("x", [""])[0]
        if not row or not xs:
            raise AddressError("a pin needs a row and a time")
        x, _, x2 = xs.partition("..")
        period = q.get("period", [context_period])[0]
        if not period:
            raise AddressError("a pin needs a period")
        return Address(period=period, highlights=(Highlight(row=row, side=side or None, x=x, x2=x2 or None,
                                                            y=q.get("y", [None])[0]),))
    raise AddressError(f"not a legacy link: '{url}'")


def parse_any(url: str, context_period: str | None = None) -> Address:
    if url.startswith(("period:", "pin:")):
        return from_legacy(url, context_period)
    return parse_address(url)


def slugify(name: str) -> str:
    keep = "".join(c.lower() if c.isascii() and c.isalnum() else "-" for c in name)
    keep = re.sub(r"-+", "-", keep).strip("-")[:48].strip("-")
    return keep or "session"


def address_link(label: str, address: Address) -> str:
    """Markdown link to a relative address."""
    esc = label.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
    return f"[{esc}]({address.relative_form()})"
