"""Runs the real app offscreen, with a mouse and a keyboard, for the tests and for screenshots."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QPoint, Qt, QTimer, Slot, qInstallMessageHandler
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest

from fxtreplay.qt.main import build


class Probe(QObject):
    def __init__(self):
        super().__init__()
        self.results: dict[int, str] = {}

    @Slot(int, str)
    def got(self, call: int, result: str) -> None:
        self.results[call] = result


class Ui:
    def __init__(self):
        self.printed: list[str] = []         # by Qt, QML and the chart page
        self.shell = build(["fxt-replay"])
        qInstallMessageHandler(lambda mode, context, text: self.printed.append(text))
        self.home = self.shell._exposed["home"]
        self.probe = Probe()
        self.shell.expose("probe", self.probe)
        self.said: list[str] = []
        self.home.message.connect(self.said.append)
        self.home.problem.connect(self.said.append)
        self._calls = 0
        assert self.shell.load()
        self.root = self.shell.engine.rootObjects()[0]
        self.wait(300)                       # until everything has its place

    @property
    def s(self):
        """The open session's bridge."""
        return self.home._current

    def wait(self, ms: int) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def until(self, condition, timeout: float = 30, what: str = "") -> None:
        end = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < end, f"timed out: {what}"
            self.wait(40)

    # ---- controls, by objectName

    def on(self, name: str, action: str) -> str:
        """Run QML code with `item` as the visible control of that name; "" if there is none. The search
        happens in QML because Python wrappers around items that come and go crash."""
        script = """(() => {
            const search = item => {
                if (!item || !item.visible) return null
                if (item.objectName === NAME) return item
                for (let i = item.children.length - 1; i >= 0; i--) {
                    const found = search(item.children[i])
                    if (found) return found
                }
                return null
            }
            let top = win.contentItem                    // up to the item that also holds the dialogs
            while (top.parent) top = top.parent
            const item = search(top)
            if (!item) return ""
            ACTION
        })()""".replace("NAME", json.dumps(name)).replace("ACTION", action)
        result = QQmlExpression(self.shell.engine.contextForObject(self.root), self.root, script).evaluate()
        return (result[0] if isinstance(result, tuple) else result) or ""

    def spot(self, name: str, middle: bool = True) -> QPoint | None:
        """Where a visible control is in the window."""
        at = "item.width / 2, item.height / 2" if middle else "0, 0"
        text = self.on(name, f"const p = item.mapToItem(null, {at}); return p.x + ' ' + p.y")
        return QPoint(*(round(float(x)) for x in text.split())) if text else None

    def shows(self, name: str) -> bool:
        return self.spot(name) is not None

    def click(self, name: str) -> None:
        p = self.spot(name)
        assert p is not None, f"no visible {name}"
        QTest.mouseMove(self.shell.window, p)
        self.wait(30)
        QTest.mouseClick(self.shell.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.wait(200)

    def type(self, name: str, text: str) -> None:
        """Replace a field's text, and leave it with Tab."""
        self.click(name)
        QTest.keyClick(self.shell.window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        for c in text:
            QTest.keyClick(self.shell.window, c)
        QTest.keyClick(self.shell.window, Qt.Key.Key_Tab)
        self.wait(50)

    # ---- the chart page

    def js(self, code: str):
        self._calls += 1
        call = self._calls
        wrapped = f"JSON.stringify((() => {{ try {{ return {{v: ({code})}} }} catch (e) {{ return {{e: String(e)}} }} }})())"
        self.on("chartView", f"item.runJavaScript({json.dumps(wrapped)}, "
                             f"r => probe.got({call}, r === undefined ? '{{}}' : r)); return 'sent'")
        self.until(lambda: call in self.probe.results, 15, code)
        out = json.loads(self.probe.results.pop(call))
        assert "e" not in out, out["e"]
        return out.get("v")

    def ready(self) -> None:
        self.until(lambda: self.js("!!window.fxtWorkspace && fxtWorkspace.cells().length > 0"), what="charts ready")
        self.wait(500)
        self.settle()

    def settle(self) -> None:
        self.until(lambda: not self.s.charts.busy, what="page drew the update")
        self.wait(100)

    def lines(self, group: str, line: str) -> list[dict]:
        return [w for w in self.js("fxtMarks.where()") if w["group"] == group and w["id"] == line]

    def drag(self, spot: dict, dy: float) -> None:
        """Drag a line from lines() with the mouse."""
        o, w, left = self.spot("chartView", middle=False), self.shell.window, Qt.MouseButton.LeftButton

        def at(part: float) -> QPoint:
            return QPoint(round(o.x() + spot["x"]), round(o.y() + spot["y"] + dy * part))

        QTest.mouseMove(w, at(0))
        self.wait(80)
        QTest.mousePress(w, left, Qt.KeyboardModifier.NoModifier, at(0))
        for i in range(1, 11):
            QTest.mouseMove(w, at(i / 10))
            self.wait(20)
        QTest.mouseRelease(w, left, Qt.KeyboardModifier.NoModifier, at(1))
        self.wait(250)

    def shot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.shell.window.grabWindow().save(str(path))

    def close(self) -> None:
        self.shell.shutdown()
