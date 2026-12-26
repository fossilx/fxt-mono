"""Dev tool: open the demo, step through its main states and save PNGs.

    python tools/screenshot.py [out_dir]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest

from fxtshell.demo.__main__ import build


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "shots")
    out.mkdir(parents=True, exist_ok=True)
    shell = build([sys.argv[0]])
    if not shell.load():
        return 1
    content = shell.window.property("content")

    def js(text: str):
        return lambda: QQmlExpression(shell.engine.contextForObject(content), content, text).evaluate()

    def shot(name: str):
        return lambda: shell.window.grabWindow().save(str(out / f"{name}.png"))

    def key(k, mod=Qt.KeyboardModifier.NoModifier):
        return lambda: QTest.keyClick(shell.window, k, mod)

    def click(text: str):
        """Click the menu bar entry `text`."""
        find = """(() => {
            const look = item => {
                if (item.text === %r && item.visible) return item.mapToItem(null, 8, 8)
                for (const child of item.children) { const hit = look(child); if (hit) return hit }
                return null
            }
            const p = look(win.contentItem.parent)
            return Math.round(p.x) + "," + Math.round(p.y)
        })()""" % text

        def run():
            value = js(find)()
            x, y = map(int, (value[0] if isinstance(value, tuple) else value).split(","))
            QTest.mouseMove(shell.window, QPoint(x, y))
            QTest.mouseClick(shell.window, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
        return run

    K = Qt.Key
    steps = [
        (900, shot("demo-dark")), (50, js("win.openSettings('demo')")), (500, shot("settings")),
        (50, js("win.modalStack[0].close()")), (300, js("theme.preview('light')")), (300, shot("demo-light")),
        (50, js("theme.endPreview()")), (100, click("&Counter")), (300, key(K.Key_Down)), (100, key(K.Key_Down)), (100, key(K.Key_Right)),
        (500, shot("menu")),
        (50, key(K.Key_Escape)), (100, key(K.Key_Escape)), (100, key(K.Key_Escape)),
        (100, js("win.actions.about.trigger()")), (500, shot("about")), (300, shell.qt.quit),
    ]
    at = 0
    for delay, step in steps:
        at += delay
        QTimer.singleShot(at, step)
    shell.qt.exec()
    shell.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
