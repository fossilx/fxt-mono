"""Markdown syntax highlighting for the notes editor's source mode (spec 50).

Exposed to QML as `MarkdownHighlighter` (import FxtJournal). Attach it to a TextArea:

    MarkdownHighlighter { document: area.textDocument; colors: theme.c; monoFamily: theme.fonts.mono }

Markdown characters stay visible but styled (markers dimmed), like a chat prompt box that
understands backticks. Colors come from theme tokens.
"""

from __future__ import annotations

import re

from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickTextDocument

QML_IMPORT_NAME = "FxtJournal"
QML_IMPORT_MAJOR_VERSION = 1

FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})(\s+)(.*)$")
QUOTE = re.compile(r"^(\s*>+\s?)")
LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])(\s+)(\[[ xX]\]\s+)?")
INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1")
BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
ITALIC = re.compile(r"(?<![*_\w])([*_])(?=\S)(.+?)(?<=\S)\1(?![*_\w])")
STRIKE = re.compile(r"(~~)(?=\S)(.+?)(?<=\S)\1")
LINK = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
TAG = re.compile(r"(?<![\w#&])#([\w][\w/-]*)")

STATE_NORMAL, STATE_FENCE = 0, 1


class _Highlighter(QSyntaxHighlighter):
    def __init__(self, document: QTextDocument, owner: "MarkdownHighlighter"):
        super().__init__(document)
        self.owner = owner

    # ---- format helpers
    def _fmt(self, color: str | None = None, *, bold: bool = False, italic: bool = False,
             mono: bool = False, bg: str | None = None, strike: bool = False, underline: bool = False,
             scale: float | None = None) -> QTextCharFormat:
        o = self.owner
        f = QTextCharFormat()
        if color:
            f.setForeground(QColor(o.color(color)))
        if bg:
            f.setBackground(QColor(o.color(bg)))
        if bold:
            f.setFontWeight(QFont.Weight.DemiBold)
        if italic:
            f.setFontItalic(True)
        if strike:
            f.setFontStrikeOut(True)
        if underline:
            f.setFontUnderline(True)
        if mono and o.monoFamily:
            f.setFontFamilies([o.monoFamily])
        if scale and o.baseSize > 0:
            f.setFontPointSize(o.baseSize * scale)
        return f

    def _merge(self, start: int, length: int, fmt: QTextCharFormat) -> None:
        """Apply `fmt` on top of whatever is already set for each char."""
        for i in range(start, start + length):
            cur = self.format(i)
            cur.merge(fmt)
            self.setFormat(i, 1, cur)

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        prev = self.previousBlockState()
        in_fence = prev == STATE_FENCE
        if FENCE.match(text):
            self.setFormat(0, len(text), self._fmt("textMuted", mono=True, bg="surfaceAlt"))
            self.setCurrentBlockState(STATE_NORMAL if in_fence else STATE_FENCE)
            return
        if in_fence:
            self.setFormat(0, len(text), self._fmt("text", mono=True, bg="surfaceAlt"))
            self.setCurrentBlockState(STATE_FENCE)
            return
        self.setCurrentBlockState(STATE_NORMAL)

        m = HEADING.match(text)
        if m:
            level = len(m.group(1))
            scale = {1: 1.35, 2: 1.22, 3: 1.1}.get(level, 1.0)
            self.setFormat(0, len(text), self._fmt("text", bold=True, scale=scale))
            self._merge(0, len(m.group(1)), self._fmt("textFaint"))
        m = QUOTE.match(text)
        if m:
            self.setFormat(0, len(text), self._fmt("textMuted", italic=True))
            self._merge(0, len(m.group(1)), self._fmt("accent"))
        m = LIST.match(text)
        if m:
            marker_start = len(m.group(1))
            self._merge(marker_start, len(m.group(2)), self._fmt("accent", bold=True))
            if m.group(4):
                start = m.end(3)
                self._merge(start, len(m.group(4).rstrip()), self._fmt("accent"))

        code_spans: list[tuple[int, int]] = []
        for m in INLINE_CODE.finditer(text):
            code_spans.append((m.start(), m.end()))
            self._merge(m.start(), m.end() - m.start(), self._fmt("text", mono=True, bg="surfaceAlt"))
            tick = len(m.group(1))
            self._merge(m.start(), tick, self._fmt("textFaint"))
            self._merge(m.end() - tick, tick, self._fmt("textFaint"))

        def in_code(pos: int) -> bool:
            return any(a <= pos < b for a, b in code_spans)

        for rx, style in ((BOLD, {"bold": True}), (ITALIC, {"italic": True}), (STRIKE, {"strike": True})):
            for m in rx.finditer(text):
                if in_code(m.start()):
                    continue
                self._merge(m.start(), m.end() - m.start(), self._fmt(**style))
                mk = len(m.group(1))
                self._merge(m.start(), mk, self._fmt("textFaint"))
                self._merge(m.end() - mk, mk, self._fmt("textFaint"))

        for m in LINK.finditer(text):
            if in_code(m.start()):
                continue
            target = m.group(2)
            if target.startswith(("pin:", "period:")):
                self._merge(m.start(1) - 1, len(m.group(1)) + 2, self._fmt("accent", bg="accentSoft"))
            else:
                self._merge(m.start(1), len(m.group(1)), self._fmt("accent", underline=True))
                self._merge(m.start(1) - 1, 1, self._fmt("textFaint"))
                self._merge(m.end(1), 1, self._fmt("textFaint"))
            self._merge(m.start(2) - 1, len(target) + 2, self._fmt("textFaint"))

        link_targets = [(m.start(2), m.end(2)) for m in LINK.finditer(text)]
        for m in TAG.finditer(text):
            pos = m.start()
            if in_code(pos) or any(a <= pos < b for a, b in link_targets):
                continue
            body = m.group(1)
            if body.replace("_", "").isdigit():
                continue
            self._merge(pos, len(body) + 1, self._fmt("accent", bg="accentSoft"))


@QmlElement
class MarkdownHighlighter(QObject):
    documentChanged = Signal()
    colorsChanged = Signal()
    monoFamilyChanged = Signal()
    baseSizeChanged = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._document: QQuickTextDocument | None = None
        self._colors: dict = {}
        self._mono = ""
        self._base = 0.0
        self._hl: _Highlighter | None = None

    def color(self, token: str) -> str:
        return self._colors.get(token, "#888888")

    def _rehighlight(self) -> None:
        if self._hl:
            self._hl.rehighlight()

    # Declared as QObject: some PySide6 builds can't register a "QQuickTextDocument*" property type.
    # QML assigns TextArea.textDocument (a QQuickTextDocument, which is a QObject) just the same.
    @Property(QObject, notify=documentChanged)
    def document(self):
        return self._document

    @document.setter
    def document(self, doc: QObject | None) -> None:
        if doc is self._document:
            return
        self._document = doc
        if self._hl:
            self._hl.setDocument(None)
            self._hl = None
        text_doc = None
        if isinstance(doc, QQuickTextDocument):
            text_doc = doc.textDocument()
        elif doc is not None and hasattr(doc, "textDocument"):
            text_doc = doc.textDocument()
        if text_doc is not None:
            self._hl = _Highlighter(text_doc, self)
        self.documentChanged.emit()

    @Property("QVariantMap", notify=colorsChanged)
    def colors(self):
        return self._colors

    @colors.setter
    def colors(self, value: dict) -> None:
        self._colors = dict(value or {})
        self.colorsChanged.emit()
        self._rehighlight()

    @Property(str, notify=monoFamilyChanged)
    def monoFamily(self):
        return self._mono

    @monoFamily.setter
    def monoFamily(self, value: str) -> None:
        self._mono = value
        self.monoFamilyChanged.emit()
        self._rehighlight()

    @Property(float, notify=baseSizeChanged)
    def baseSize(self):
        return self._base

    @baseSize.setter
    def baseSize(self, value: float) -> None:
        self._base = value
        self.baseSizeChanged.emit()
        self._rehighlight()
