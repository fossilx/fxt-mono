"""Dev tool: launch the app, drive it through its main states and save screenshots.

    python tools/screenshot.py out_dir [--theme light] [--width 1440]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import shiboken6  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, Qt, QTimer  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402

from fxt_journal.qt.app import build  # noqa: E402


def arg(name: str, default: str) -> str:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "shots")
    out.mkdir(parents=True, exist_ok=True)
    app, engine = build([sys.argv[0]])
    if not engine.rootObjects():
        return 1
    root = engine.rootObjects()[0]
    win = shiboken6.wrapInstance(shiboken6.getCppPointer(root)[0], QQuickWindow)
    theme, app_bridge, session = app._bridges[:3]
    if "--theme" in sys.argv:
        theme.select(arg("--theme", "dark"))
    win.setProperty("width", int(arg("--width", "1440")))
    win.setProperty("height", int(arg("--height", "1000")))
    prefix = arg("--prefix", "")

    def child(name: str) -> QObject:
        return root.findChild(QObject, name)

    def call(name: str, method: str):
        return lambda: QMetaObject.invokeMethod(child(name), method)

    def shot(name: str):
        def f():
            win.grabWindow().save(str(out / f"{prefix}{name}.png"))
            print("saved", prefix + name, flush=True)
        return f

    def create():
        r = json.loads(session.create("EURUSD weekly", "weekly_random", json.dumps({
            "symbol": "EURUSD", "bar_interval": "4H", "lookback_weeks": 8,
            "first_week": "2024-01-08", "last_week": "2024-06-24"}), "in_order", ""))
        print("create:", r["ok"], flush=True)

    plan = [
        (1500, shot("01-home")),
        (100, call("newSessionDialog", "open")),
        (800, shot("02-new-session")),
        (100, call("newSessionDialog", "close")),
        (300, create),
        (5000, shot("03-analysis")),
        (100, call("sessionScreen", "doReveal")),
        (5500, shot("04-reveal")),
        (100, call("themePopup", "open")),
        (800, shot("05-theme-popup")),
        (100, call("themePopup", "close")),
        (100, call("settingsDialog", "open")),
        (800, shot("06-settings")),
        (100, call("settingsDialog", "close")),
        (100, lambda: app_bridge.setWindowEffects(False)),
        (100, call("restartPrompt", "open")),
        (800, shot("07-restart-prompt")),
        (100, lambda: app_bridge.setWindowEffects(True)),
        (100, call("restartPrompt", "close")),
    ]
    if "--short" in sys.argv:
        plan = [p for p in plan if "03" in getattr(p[1], "__qualname__", "") or True][:6]
    t = 0
    for delay, fn in plan:
        t += delay
        QTimer.singleShot(t, fn)
    QTimer.singleShot(t + 500, app.quit)
    code = app.exec()
    del engine
    return code


if __name__ == "__main__":
    sys.exit(main())
