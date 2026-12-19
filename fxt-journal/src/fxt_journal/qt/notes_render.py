"""Rendered notes for QML: Markdown → rich text, link routing (spec 50).

Exposed as `markdown`. Rendering itself is front-end neutral (app/markdown_html.py); this adds
the theme, fonts, the open session's periods, image sizes and a small cache.
"""

from __future__ import annotations

import hashlib
import tempfile
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QImageReader

from ..app.markdown_html import RenderContext, render, toggle_task
from .bridges import SessionBridge, ThemeBridge


# Markers inside rendered notes (24×24 grid, same style as Icon.qml). Rich text can't host QML
# items, so these are written once per colour as small SVG files and referenced as images.
NOTE_ICONS = {
    "check": '<rect x="4.5" y="4.5" width="15" height="15" rx="3" fill="none" stroke="{c}" stroke-width="1.7"/>',
    "checked": '<rect x="4.5" y="4.5" width="15" height="15" rx="3" fill="{c}"/>'
               '<path d="M8 12.3 L10.8 15 L16 9.5" fill="none" stroke="{bg}" stroke-width="2" '
               'stroke-linecap="round" stroke-linejoin="round"/>',
    "period": '<path d="M5 5.5 L19 5.5 L19 18.5 L5 18.5 Z M5 9.5 L19 9.5 M9 3.5 L9 7 M15 3.5 L15 7" fill="none" '
              'stroke="{c}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"/>',
    "pin": '<path d="M12 21 C12 21 5.5 14.5 5.5 9.8 A6.5 6.5 0 0 1 18.5 9.8 C18.5 14.5 12 21 12 21 Z" fill="none" '
           'stroke="{c}" stroke-width="1.7" stroke-linejoin="round"/><circle cx="12" cy="9.8" r="2.3" fill="{c}"/>',
    "lock": '<path d="M8 11 L8 8 Q8 4.5 12 4.5 Q16 4.5 16 8 L16 11 M5.5 11 L18.5 11 L18.5 19.5 L5.5 19.5 Z" '
            'fill="none" stroke="{c}" stroke-width="1.7" stroke-linejoin="round"/>',
    "image": '<path d="M4.5 5.5 L19.5 5.5 L19.5 18.5 L4.5 18.5 Z M4.5 15.5 L9.5 11 L13 14 L15.5 12 L19.5 15.5" '
             'fill="none" stroke="{c}" stroke-width="1.7" stroke-linejoin="round"/><circle cx="15" cy="9" r="1.5" fill="{c}"/>',
}
_ICON_DIR = Path(tempfile.gettempdir()) / "fxt-journal-note-icons"


def _svg_color(value: str) -> tuple[str, float]:
    c = QColor(value)
    return c.name(QColor.NameFormat.HexRgb), c.alphaF()


def _icon_url(name: str, color: str, background: str) -> str | None:
    shape = NOTE_ICONS.get(name)
    if shape is None:
        return None
    rgb, alpha = _svg_color(color)
    bg, _ = _svg_color(background)
    key = hashlib.sha1(f"{name}|{rgb}|{alpha:.3f}|{bg}".encode()).hexdigest()[:16]
    path = _ICON_DIR / f"{name}-{key}.svg"
    if not path.exists():
        _ICON_DIR.mkdir(parents=True, exist_ok=True)
        body = shape.format(c=rgb, bg=bg)
        # drawn at 2x so it stays sharp when scaled down to text size (and on high-DPI screens)
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24" '
                        f'opacity="{alpha:.3f}">{body}</svg>', encoding="utf-8")
    return QUrl.fromLocalFile(str(path)).toString()


def _image_size(path: str) -> tuple[int, int] | None:
    reader = QImageReader(path)
    size = reader.size()
    return (size.width(), size.height()) if size.isValid() else None


class MarkdownBridge(QObject):
    changed = Signal()                       # re-render: theme, fonts or period statuses changed
    linkRequested = Signal(str, str)         # (url, the note's period id) for the page to follow
    pinRequested = Signal(str)               # a panel asked to pin a point/range (JSON) for the page

    CACHE = 512

    def __init__(self, theme: ThemeBridge, session: SessionBridge):
        super().__init__()
        self._theme = theme
        self._session = session
        self._version = 0
        self._cache: OrderedDict[tuple, str] = OrderedDict()
        self._index: dict | None = None
        theme.changed.connect(self._bump)
        session.sessionChanged.connect(self._bump)

    def _bump(self) -> None:
        self._version += 1
        self._index = None
        self._cache.clear()
        self.changed.emit()

    @Property(int, notify=changed)
    def version(self) -> int:
        return self._version

    def _link_index(self) -> dict:
        if self._index is None:
            self._index = self._session.link_index()
        return self._index

    @Slot(str, str, int, result=str)
    def render(self, text: str, context_period: str, version: int = 0) -> str:
        key = (text, context_period, self._version)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        fonts = self._theme.fonts
        index = self._link_index()
        ctx = RenderContext(
            colors={k: str(v) for k, v in self._theme.c.items()},
            ui_font=fonts["ui"], mono_font=fonts["mono"],
            size_pt=float(fonts["uiSize"]), mono_size_pt=float(fonts["monoSize"]),
            dark=self._theme.mode != "light",
            period_status={pid: v["status"] for pid, v in index.items()},
            # link fragments may name a row or a page (one namespace, spec 06)
            period_rows={pid: set(v["rows"]) | set(v.get("pages", [])) | {"reveal"} for pid, v in index.items()},
            context_period=context_period,
            session_slug=self._session.current_slug(),
            image_size=_image_size,
            icon=lambda name, color: _icon_url(name, color, str(self._theme.c.get("surface", "#000000"))),
        )
        out = render(text, ctx)
        self._cache[key] = out
        if len(self._cache) > self.CACHE:
            self._cache.popitem(last=False)
        return out

    @Slot(str, int, result=str)
    def toggleTask(self, text: str, line: int) -> str:
        return toggle_task(text, line)

    @Slot(str)
    def requestPin(self, request_json: str) -> None:
        self.pinRequested.emit(request_json)

    @Slot(str, str)
    def follow(self, url: str, context_period: str) -> None:
        self.linkRequested.emit(url, context_period)
