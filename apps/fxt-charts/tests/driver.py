"""Runs the real app for a test or a screenshot, and lets Python evaluate code in the chart page."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QEventLoop, QPoint, QTimer, Slot
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest

from fxtcharts.qt.app import build


class Probe(QObject):
    def __init__(self):
        super().__init__()
        self.results: dict[int, str] = {}

    @Slot(int, str)
    def got(self, call: int, result: str) -> None:
        self.results[call] = result


class Driver:
    def __init__(self):
        self.shell = build(["fxt-charts"])
        self.probe = Probe()
        self.shell.expose("probe", self.probe)
        self.charts = self.shell._exposed["charts"]
        self.errors: list[str] = []
        self.charts.failed.connect(self.errors.append)
        self._calls = 0
        assert self.shell.load()
        self.root = self.shell.engine.rootObjects()[0]          # keeps the objects found below alive
        self.view = self.root.findChild(QObject, "chartView")

    def wait(self, ms: int) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def until(self, condition, timeout: float = 30, what: str = "") -> None:
        end = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < end, f"timed out: {what}"
            self.wait(40)

    def js(self, code: str):
        """The value of a JavaScript expression in the page (it must be JSON-able)."""
        self._calls += 1
        call = self._calls
        wrapped = f"JSON.stringify((() => {{ try {{ return {{v: ({code})}} }} catch (e) {{ return {{e: String(e)}} }} }})())"
        script = f"web.runJavaScript({json.dumps(wrapped)}, r => probe.got({call}, r === undefined ? '{{}}' : r))"
        QQmlExpression(self.shell.engine.contextForObject(self.view), self.view, script).evaluate()
        self.until(lambda: call in self.probe.results, 15, code)
        out = json.loads(self.probe.results.pop(call))
        assert "e" not in out, out["e"]
        return out.get("v")

    def ready(self) -> None:
        """Wait until every chart has bars and every indicator has drawn."""
        self.until(lambda: self.js("""!!window.fxtWorkspace && fxtWorkspace.cells().every(c => {
            const s = c.chart.inspect(); return s.bars.count > 0 && s.indicators.every(i => i.series.length); })"""),
                   what="charts ready")

    def settle(self) -> None:
        self.until(lambda: not self.charts._waiting, what="page drew the update")
        self.wait(150)

    def click(self, x: float, y: float) -> None:
        """Click at page coordinates."""
        p = self.view.mapToScene(QPoint(0, 0))
        QTest.mouseMove(self.shell.window, QPoint(int(p.x() + x), int(p.y() + y)))
        self.wait(60)
        QTest.mouseClick(self.shell.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(p.x() + x), int(p.y() + y)))
        self.wait(200)

    def shot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.shell.window.grabWindow().save(str(path))

    def close(self) -> None:
        self.shell.shutdown()
