"""Markdown → HTML for rendered notes (spec 50). No Qt.

The output targets Qt's rich-text engine (a subset of HTML 4 with limited CSS), so everything is
styled inline and a few constructs use table tricks (code blocks and quotes get a box or a bar).
It is also plain, valid HTML for a future web front end.

Supported: CommonMark, GitHub tables, strikethrough, task lists (clickable: `task:<line>` links),
autolinked URLs, footnotes, definition lists, fenced code with syntax highlighting (Pygments),
`#tags` (`tag:<name>` links), period links and pins (spec 50 *Links*), local images.
Raw HTML in notes is shown as text, never interpreted.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.footnote import footnote_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

from ..core.notes import _TAG

ELIGIBLE = ("analyzed", "complete")
EXTERNAL_SCHEMES = ("http", "https", "mailto")
_TASK = re.compile(r"^\[([ xX])\][ \t]+")


@dataclass
class RenderContext:
    """What rendering needs to know besides the text."""

    colors: dict[str, str]                         # theme colour tokens (theme.c)
    ui_font: str = "Inter"
    mono_font: str = "Fira Code"
    size_pt: float = 10.5                           # body text size
    mono_size_pt: float = 10.0
    dark: bool = True
    period_status: dict[str, str] = field(default_factory=dict)    # period id -> status
    period_rows: dict[str, set[str]] = field(default_factory=dict) # period id -> row ids
    context_period: str = ""                        # the note's own period ("" = session notes)
    session_slug: str = ""                          # the open session (absolute addresses to it are local)
    image_size: Callable[[str], tuple[int, int] | None] = lambda path: None
    # icon(name, colour) -> image URL, so markers are drawn icons rather than font glyphs;
    # names: check, checked, period, pin, lock, image. None falls back to a text glyph.
    icon: Callable[[str, str], str | None] = lambda name, color: None
    max_image_width: int = 560

    def c(self, key: str, fallback: str = "#888888") -> str:
        return self.colors.get(key, fallback)


# --------------------------------------------------------------------------- parser

def _parser() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"linkify": True, "html": False})
    md.enable(["table", "strikethrough", "linkify"])
    md.use(footnote_plugin).use(deflist_plugin)
    md.core.ruler.push("fxt_tasks", _tasks_rule)
    md.core.ruler.push("fxt_tags", _tags_rule)
    md.validateLink = _validate_link
    return md


def _validate_link(url: str) -> bool:
    scheme = url.split(":", 1)[0].lower() if ":" in url else ""
    if scheme in ("javascript", "vbscript", "data"):
        return False
    return True


def _tasks_rule(state) -> None:
    """`- [ ] x` / `- [x] x`: mark the list item and strip the marker from its text."""
    tokens = state.tokens
    for i, tok in enumerate(tokens):
        if tok.type != "inline" or i < 2 or tokens[i - 1].type != "paragraph_open" \
                or tokens[i - 2].type != "list_item_open":
            continue
        m = _TASK.match(tok.content)
        if not m or not tok.children or tok.children[0].type != "text":
            continue
        first = tok.children[0]
        if not first.content.startswith(m.group(0)):
            continue
        first.content = first.content[len(m.group(0)):]
        item = tokens[i - 2]
        item.meta["task"] = m.group(1) != " "
        item.meta["task_line"] = item.map[0] if item.map else -1
    # A list whose items are all tasks is drawn without bullets (Qt can't hide bullets per item).
    for i, tok in enumerate(tokens):
        if tok.type not in ("bullet_list_open", "ordered_list_open"):
            continue
        items, depth = [], 0
        for t in tokens[i + 1:]:
            if t.type in ("bullet_list_open", "ordered_list_open"):
                depth += 1
            elif t.type in ("bullet_list_close", "ordered_list_close"):
                if depth == 0:
                    break
                depth -= 1
            elif t.type == "list_item_open" and depth == 0:
                items.append(t)
        tok.meta["tasks"] = bool(items) and all("task" in t.meta for t in items)


def _tags_rule(state) -> None:
    """Split `#tags` out of text into their own tokens (not inside links or code)."""
    for tok in state.tokens:
        if tok.type != "inline" or not tok.children:
            continue
        out: list[Token] = []
        in_link = 0
        for child in tok.children:
            if child.type == "link_open":
                in_link += 1
            elif child.type == "link_close":
                in_link -= 1
            if child.type != "text" or in_link or "#" not in child.content:
                out.append(child)
                continue
            pos = 0
            for m in _TAG.finditer(child.content):
                display = m.group(1).rstrip("/-")
                if not display or display.replace("_", "").isdigit():
                    continue
                if m.start() > pos:
                    out.append(_text(child.content[pos:m.start()]))
                t = Token("fxt_tag", "", 0)
                t.content = display
                out.append(t)
                pos = m.start() + 1 + len(display)
            if pos < len(child.content):
                out.append(_text(child.content[pos:]))
        tok.children = out


def _text(content: str) -> Token:
    t = Token("text", "", 0)
    t.content = content
    return t


_MD = _parser()


# --------------------------------------------------------------------------- renderer

class _Renderer:
    def __init__(self, ctx: RenderContext):
        self.ctx = ctx
        self.formatter = HtmlFormatter(nowrap=True, noclasses=True,
                                       style="github-dark" if ctx.dark else "default")

    # ---- helpers
    def esc(self, s: str) -> str:
        return html.escape(s, quote=True)

    GLYPHS = {"check": "☐", "checked": "☑", "period": "▸", "pin": "⌖", "lock": "🔒", "image": "🖼"}

    def icon(self, name: str, color: str) -> str:
        src = self.ctx.icon(name, color)
        if not src:
            return self.GLYPHS[name]
        size = round(self.ctx.size_pt * 1.45)
        return f'<img src="{self.esc(src)}" width="{size}" height="{size}" style="vertical-align: middle"/>'

    def link_kind(self, href: str) -> tuple[str, str, str]:
        """(kind, href to emit, tooltip). kind: external | period | pin | locked | broken | anchor | other."""
        if href.startswith("#"):
            return "anchor", href, ""
        scheme = href.split(":", 1)[0].lower() if ":" in href else ""
        if scheme in EXTERNAL_SCHEMES:
            return "external", href, href
        if scheme in ("period", "pin", "fxt"):
            target = self.link_target(scheme, href)
            if target is None:
                return "broken", "broken:" + href, "Broken link"
            period, row, kind, other = target
            if other:                                    # another session: checked when followed
                return kind, href, f"Session '{other}'"
            status = self.ctx.period_status.get(period)
            if status is None:
                return "broken", "broken:" + href, "No such period"
            if row and row not in self.ctx.period_rows.get(period, {row}):
                return "broken", "broken:" + href, f"No row or page '{row}' in that period"
            if period != self.ctx.context_period and status not in ELIGIBLE:
                return "locked", "locked:" + href, "This period hasn't been analyzed yet"
            return kind, href, ""
        return "other", "", href

    def link_target(self, scheme: str, href: str) -> tuple[str, str, str, str] | None:
        """(period id, row/page id or "", "period" | "pin", other session slug or "")."""
        rest = href.split(":", 1)[1]
        if scheme == "fxt":
            from ..core.address import AddressError, parse_address
            try:
                a = parse_address(href)
            except AddressError:
                return None
            if a.session and a.session != self.ctx.session_slug:
                h = a.highlights[0] if a.highlights else None
                return a.period or "", "", "pin" if h and h.x else "period", a.session
            period = a.period or self.ctx.context_period
            if not period:
                return None
            h = a.highlights[0] if a.highlights else None
            return period, (h.row if h else a.page) or "", "pin" if h and h.x else "period", ""
        if scheme == "period":
            period, _, frag = rest.partition("#")
            row = frag.split("/", 1)[0]
            return (unquote(period), row, "period", "") if period else None
        parts = urlsplit("x:" + rest)
        row = parts.path.split("/", 1)[0]
        query = parse_qs(parts.query)
        period = query.get("period", [self.ctx.context_period])[0]
        if not row or not period:
            return None
        return period, row, "pin", ""

    # ---- block rules
    def render(self, tokens: list[Token]) -> str:
        out: list[str] = []
        self.stack: list[str] = []
        self.lists: list[bool] = []
        for i, tok in enumerate(tokens):
            out.append(self.block(tokens, i))
        return "".join(out)

    def block(self, tokens: list[Token], i: int) -> str:  # noqa: C901 - one switch over token types
        t = tokens[i]
        c = self.ctx
        tight = t.hidden
        match t.type:
            case "heading_open":
                level = int(t.tag[1])
                scale = {1: 1.6, 2: 1.35, 3: 1.17}.get(level, 1.0)
                top = 4 if i == 0 else {1: 14, 2: 12}.get(level, 10)
                return (f'<p style="margin-top:{top}px; margin-bottom:6px; font-size:{c.size_pt * scale:.1f}pt; '
                        f'font-weight:{700 if level <= 3 else 600}; color:{c.c("text")}">')
            case "heading_close":
                return "</p>"
            case "paragraph_open":
                return "" if tight else '<p style="margin-top:0px; margin-bottom:8px">'
            case "paragraph_close":
                return "" if tight else "</p>"
            case "inline":
                return self.inline(t.children or [])
            case "bullet_list_open" | "ordered_list_open":
                self.lists.append(bool(t.meta.get("tasks")))
                if t.meta.get("tasks"):
                    return f'<div style="margin-left:{8 + 18 * (len(self.lists) - 1)}px; margin-bottom:8px">'
                tag = "ul" if t.type == "bullet_list_open" else "ol"
                start = f' start="{t.attrGet("start")}"' if t.attrGet("start") else ""
                return (f'<{tag}{start} style="margin-top:0px; margin-bottom:{8 if len(self.lists) == 1 else 0}px; '
                        f'-qt-list-indent:{len(self.lists)}">')
            case "bullet_list_close" | "ordered_list_close":
                if self.lists.pop():
                    return "</div>"
                return f"</{'ul' if t.type == 'bullet_list_close' else 'ol'}>"
            case "list_item_open":
                if "task" in t.meta:
                    done = t.meta["task"]
                    color = c.c("accent") if done else c.c("textMuted")
                    box = self.icon("checked" if done else "check", color)
                    in_task_list = bool(self.lists and self.lists[-1])
                    self.stack.append(("task-done" if done else "task") + ("" if in_task_list else "-li"))
                    opener = '<p style="margin-top:0px; margin-bottom:3px">' if in_task_list \
                        else '<li style="margin-bottom:2px">'
                    return (opener + f'<a href="task:{t.meta["task_line"]}" '
                            f'style="color:{color}; text-decoration:none">{box}</a>&nbsp;'
                            + (f'<span style="color:{c.c("textMuted")}">' if done else ""))
                self.stack.append("li")
                return '<li style="margin-bottom:2px">'
            case "list_item_close":
                kind = self.stack.pop() if self.stack else "li"
                if kind.startswith("task"):
                    return ("</span>" if kind.startswith("task-done") else "") + \
                        ("</li>" if kind.endswith("-li") else "</p>")
                return "</li>"
            case "blockquote_open":
                return (f'<table cellspacing="0" cellpadding="0" width="100%" style="margin-bottom:8px"><tr>'
                        f'<td width="3" bgcolor="{c.c("borderStrong", c.c("border"))}"></td>'
                        f'<td style="padding-left:10px; color:{c.c("textMuted")}">')
            case "blockquote_close":
                return "</td></tr></table>"
            case "hr":
                return f'<hr style="color:{c.c("border")}"/>'
            case "fence" | "code_block":
                return self.code_block(t)
            case "table_open":
                return (f'<table cellspacing="0" cellpadding="5" border="1" '
                        f'style="border-collapse:collapse; border-color:{c.c("border")}; margin-bottom:8px">')
            case "table_close":
                return "</table>"
            case "thead_open" | "thead_close" | "tbody_open" | "tbody_close":
                return ""
            case "tr_open":
                return "<tr>"
            case "tr_close":
                return "</tr>"
            case "th_open" | "td_open":
                align = (t.attrGet("style") or "").replace("text-align:", "")
                attrs = f' align="{align}"' if align else ""
                if t.type == "th_open":
                    return f'<th{attrs} bgcolor="{c.c("surfaceAlt")}" style="font-weight:600">'
                return f"<td{attrs}>"
            case "th_close":
                return "</th>"
            case "td_close":
                return "</td>"
            case "dl_open":
                return '<dl style="margin-top:0px; margin-bottom:8px">'
            case "dl_close":
                return "</dl>"
            case "dt_open":
                return '<dt style="font-weight:600">'
            case "dt_close":
                return "</dt>"
            case "dd_open":
                return '<dd style="margin-left:18px">'
            case "dd_close":
                return "</dd>"
            case "footnote_block_open":
                return (f'<hr style="color:{c.c("border")}"/>'
                        f'<ol style="margin-top:0px; font-size:{c.size_pt * 0.9:.1f}pt; color:{c.c("textMuted")}">')
            case "footnote_block_close":
                return "</ol>"
            case "footnote_open":
                return "<li>"
            case "footnote_close":
                return "</li>"
            case "footnote_anchor":
                return ""
            case "html_block":
                return f"<p>{self.esc(t.content)}</p>"
        return ""

    def code_block(self, t: Token) -> str:
        c = self.ctx
        lang = (t.info or "").strip().split()[0] if t.info else ""
        code = t.content.rstrip("\n")
        body = None
        if lang:
            try:
                body = highlight(code, get_lexer_by_name(lang), self.formatter).rstrip("\n")
            except ClassNotFound:
                body = None
        if body is None:
            body = self.esc(code)
        label = (f'<p align="right" style="margin:0px; font-size:{c.mono_size_pt * 0.8:.1f}pt; '
                 f'color:{c.c("textFaint")}">{self.esc(lang)}</p>') if lang else ""
        return (f'<table cellspacing="0" cellpadding="8" width="100%" bgcolor="{c.c("surfaceAlt")}" '
                f'style="margin-bottom:8px"><tr><td>{label}'
                f'<pre style="margin:0px; font-family:\'{c.mono_font}\'; font-size:{c.mono_size_pt:.1f}pt; '
                f'color:{c.c("text")}; white-space:pre-wrap">{body}</pre></td></tr></table>')

    # ---- inline rules
    def inline(self, children: list[Token]) -> str:  # noqa: C901
        c = self.ctx
        out: list[str] = []
        link_end: list[str] = []
        for t in children:
            match t.type:
                case "text":
                    out.append(self.esc(t.content))
                case "softbreak":
                    out.append(" ")
                case "hardbreak":
                    out.append("<br/>")
                case "strong_open":
                    out.append("<b>")
                case "strong_close":
                    out.append("</b>")
                case "em_open":
                    out.append("<i>")
                case "em_close":
                    out.append("</i>")
                case "s_open":
                    out.append("<s>")
                case "s_close":
                    out.append("</s>")
                case "code_inline":
                    out.append(f'<code style="font-family:\'{c.mono_font}\'; font-size:{c.mono_size_pt * 0.95:.1f}pt; '
                               f'background-color:{c.c("surfaceAlt")}; color:{c.c("text")}">'
                               f'&nbsp;{self.esc(t.content)}&nbsp;</code>')
                case "fxt_tag":
                    out.append(f'<a href="tag:{self.esc(t.content.lower())}" style="color:{c.c("accent")}; '
                               f'background-color:{c.c("accentSoft")}; text-decoration:none">'
                               f'&nbsp;#{self.esc(t.content)}&nbsp;</a>')
                case "link_open":
                    out.append(self.link_open(t.attrGet("href") or "", link_end))
                case "link_close":
                    out.append(link_end.pop() if link_end else "</a>")
                case "image":
                    out.append(self.image(t))
                case "footnote_ref":
                    n = t.meta.get("id", 0) + 1
                    out.append(f'<sup style="color:{c.c("accent")}">[{n}]</sup>')
                case "html_inline":
                    out.append(self.esc(t.content))
                case _:
                    if t.content:
                        out.append(self.esc(t.content))
        return "".join(out)

    def link_open(self, href: str, link_end: list[str]) -> str:
        c = self.ctx
        kind, target, tip = self.link_kind(href)
        title = f' title="{self.esc(tip)}"' if tip else ""
        if kind == "external":
            link_end.append("</a>")
            return f'<a href="{self.esc(target)}"{title} style="color:{c.c("accent")}">'
        if kind in ("period", "pin"):
            prefix = self.icon("period" if kind == "period" else "pin", c.c("accent"))
            link_end.append("&nbsp;</a>")
            return (f'<a href="{self.esc(target)}" style="color:{c.c("accent")}; background-color:{c.c("accentSoft")}; '
                    f'text-decoration:none">&nbsp;{prefix}&nbsp;')
        if kind == "locked":
            link_end.append("</a>")
            return (f'<a href="{self.esc(target)}"{title} style="color:{c.c("textFaint")}; text-decoration:none">'
                    f'{self.icon("lock", c.c("textFaint"))}&nbsp;')
        if kind == "broken":
            link_end.append("</s></a>")
            return (f'<a href="{self.esc(target)}"{title} style="color:{c.c("negative", c.c("textMuted"))}; '
                    f'text-decoration:none"><s>')
        if kind == "anchor":
            link_end.append("</span>")
            return f'<span style="color:{c.c("accent")}">'
        link_end.append("</span>")                      # unknown scheme: plain text, not clickable
        return f'<span style="color:{c.c("textMuted")}">'

    def image(self, t: Token) -> str:
        c = self.ctx
        src = t.attrGet("src") or ""
        alt = self.esc("".join(ch.content for ch in (t.children or [])) or t.content or "image")
        path = src[7:] if src.startswith("file://") else src
        if path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", path):
            size = c.image_size(path)
            if size:
                w, h = size
                if w > c.max_image_width:
                    w, h = c.max_image_width, round(h * c.max_image_width / w)
                return f'<img src="{self.esc(Path(path).as_uri())}" width="{w}" height="{h}" alt="{alt}"/>'
        if src.startswith(("http://", "https://")):
            return f'<a href="{self.esc(src)}" style="color:{c.c("accent")}">{self.icon("image", c.c("accent"))}&nbsp;{alt}</a>'
        return (f'<span style="color:{c.c("textFaint")}" title="Image not found">'
                f'{self.icon("image", c.c("textFaint"))}&nbsp;{alt}</span>')


def render(text: str, ctx: RenderContext) -> str:
    """Render note Markdown to rich-text HTML."""
    tokens = _MD.parse(text, {})
    body = _Renderer(ctx).render(tokens)
    return (f'<div style="font-family:\'{ctx.ui_font}\'; font-size:{ctx.size_pt:.1f}pt; '
            f'color:{ctx.c("text")}">{body}</div>')


def toggle_task(text: str, line: int) -> str:
    """Flip the task checkbox on source line `line` (0-based). Unchanged if it isn't a task line."""
    lines = text.split("\n")
    if not 0 <= line < len(lines):
        return text
    m = re.match(r"^((?:\s*>)*\s*(?:[-*+]|\d+[.)])\s+)\[([ xX])\]", lines[line])
    if not m:
        return text
    mark = " " if m.group(2) in "xX" else "x"
    lines[line] = lines[line][:m.start(2)] + mark + lines[line][m.end(2):]
    return "\n".join(lines)
