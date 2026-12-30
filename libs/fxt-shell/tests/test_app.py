"""The demo in a real (offscreen) window. One process can hold one QGuiApplication, so one test."""

import json
import subprocess
import sys

import pytest


def test_no_qt_in_the_plain_modules():
    code = ("import sys, fxtshell, fxtshell.themes, fxtshell.settings.builtin, fxtshell.platform_profile;"
            "assert not [m for m in sys.modules if m.startswith('PySide6')]")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_demo_window(capfd):
    from PySide6.QtCore import QObject, QTimer
    from PySide6.QtQml import QQmlExpression

    from fxtshell.demo.__main__ import build

    shell = build(["test"])
    with pytest.raises(ValueError):
        shell.expose("theme", 1)
    assert shell.load()
    root = shell.engine.rootObjects()[0]
    content = root.property("content")

    def js(text):
        value = QQmlExpression(shell.engine.contextForObject(content), content, text).evaluate()
        return value[0] if isinstance(value, tuple) else value

    changed = []
    shell.prefs.sectionChanged.connect(changed.append)
    assert shell.prefs.set("demo", "step", 5) == ""
    assert "Counter step" in shell.prefs.set("demo", "step", 50)         # out of range: message, no change
    assert shell.section("demo").step == 5 and changed == ["demo"]
    js("counter.add(cfg.step)")
    assert root.property("title") == "Counter 5 — fxt-shell demo"

    shell.prefs.set("appearance", "theme_id", "light")
    assert shell.theme.mode == "light" and js("theme.c.bg") == "#f4f5f7"
    shell.prefs.set("window", "window_effects", False)
    assert shell.app.property("restartNeeded")

    js("win.openSettings('demo')")
    js("dialog.open()")
    QTimer.singleShot(600, shell.qt.quit)
    shell.qt.exec()
    assert len(root.property("modalStack").toVariant()) == 2
    assert root.findChild(QObject, "demoDialog").property("visible")

    shell.prefs.reset("demo", "step")
    assert shell.section("demo").step == 1
    shell.shutdown()
    saved = json.loads(shell.store.path.read_text())
    assert saved["theme_id"] == "light" and saved["sections"] == {}
    err = capfd.readouterr().err
    assert ".qml" not in err, err                                         # no binding errors or warnings


MENU = """
import sys, time
from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QEventLoop
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest
from fxtshell import AppInfo
from pathlib import Path
home = Path(sys.argv[1])
AppInfo.config_dir = property(lambda self: home)
from fxtshell.demo.__main__ import build

shell = build(["test"])
if "native" in sys.argv:
    shell.settings.native_title_bar = True
assert shell.load()
root = shell.engine.rootObjects()[0]
content = root.property("content")
def js(text):
    value = QQmlExpression(shell.engine.contextForObject(content), content, text).evaluate()
    return value[0] if isinstance(value, tuple) else value
def wait(ms=250):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()
def key(k, mod=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(shell.window, k, mod); wait()
K, ALT, CTRL = Qt.Key, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.ControlModifier
wait(400)
QTest.mouseMove(shell.window, QPoint(500, 600))          # a pointer resting on the menu bar would pick the menu
key(K.Key_C, ALT)
key(K.Key_A)                                             # Alt+C, A: Counter > Add
assert js("counter.value") == 1, js("counter.value")
key(K.Key_Up, CTRL)                                      # the entry's shortcut
assert js("counter.value") == 2, js("counter.value")
key(K.Key_V, ALT); key(K.Key_C)                          # View > Theme colors, twice: a check mark
assert shell.section("demo").show_swatches is False
key(K.Key_V, ALT); key(K.Key_C)
assert shell.section("demo").show_swatches is True
key(K.Key_Comma, CTRL)
assert root.findChild(QObject, "settingsDialog").property("visible")
key(K.Key_C, ALT); key(K.Key_A)                          # a dialog is open: the menu stays shut
assert js("counter.value") == 2
key(K.Key_Escape); key(K.Key_Escape)                     # clears the search (it got those letters), then closes
assert not root.findChild(QObject, "settingsDialog").property("visible")
key(K.Key_H, ALT); key(K.Key_A)
assert root.findChild(QObject, "aboutDialog").property("visible")
key(K.Key_Escape)
key(K.Key_F11); assert root.property("visibility") == shell.window.Visibility.FullScreen
key(K.Key_F11); assert root.property("visibility") != shell.window.Visibility.FullScreen
QTimer.singleShot(5000, lambda: sys.exit("Exit did nothing"))
QTimer.singleShot(0, lambda: (key(K.Key_F, ALT), key(K.Key_X)))     # File > Exit ends the app
shell.qt.exec(); shell.shutdown()
assert (home / "settings.json").exists()
print("done")
"""


@pytest.mark.parametrize("frame", ["own", "native"])
def test_menu(tmp_path, frame):
    r = subprocess.run([sys.executable, "-c", MENU, str(tmp_path), frame], capture_output=True, text=True, timeout=60)
    assert r.stdout.strip().endswith("done") and ".qml" not in r.stderr, r.stdout + r.stderr


MESSAGES = """
import sys, json
from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QEventLoop
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest
from fxtshell import AppInfo
from pathlib import Path
home = Path(sys.argv[1])
AppInfo.config_dir = property(lambda self: home)
from fxtshell.demo.__main__ import build

shell = build(["test"])
assert shell.load()
root, log = shell.engine.rootObjects()[0], shell.messages
content = root.property("content")
def js(text):
    value = QQmlExpression(shell.engine.contextForObject(content), content, text).evaluate()
    return value[0] if isinstance(value, tuple) else value
def wait(ms=250):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()
panel, rows = (root.findChild(QObject, n) for n in ("messagePanel", "messageList"))
wait(300)
js("win.toast('Saved')"); log.add("No prices for that day", "warning"); log.add("  ")
assert [(m.level, m.text) for m in log.items] == [("info", "Saved"), ("warning", "No prices for that day")]
assert log.unread == 2 and not panel.property("visible")
QTest.keyClick(shell.window, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier); wait()
assert panel.property("visible") and log.unread == 0 and rows.property("count") == 2
for n in range(2100):
    log.add(f"Message {n}")
wait()
assert log.count == 2000 and log.items[-1].text == "Message 2099" and rows.property("atYEnd")
height, top = panel.property("height"), panel.mapToScene(QPoint(300, 1)).toPoint()
QTest.mousePress(shell.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, top)
for y in (10, 25, 40):
    QTest.mouseMove(shell.window, top - QPoint(0, y)); wait(30)
QTest.mouseRelease(shell.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, top - QPoint(0, 40)); wait()
assert abs(panel.property("height") - height - 40) <= 2, (height, panel.property("height"))
log.copy()
assert shell.qt.clipboard().text().endswith("info     Message 2099")
log.clear(); assert rows.property("count") == 0
QTimer.singleShot(0, root.close); shell.qt.exec(); shell.shutdown()
saved = json.loads((home / "settings.json").read_text())
assert saved["console_open"] and saved["console_height"] == height + 40, saved
print("done")
"""


def test_messages(tmp_path):
    r = subprocess.run([sys.executable, "-c", MESSAGES, str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert r.stdout.strip().endswith("done") and ".qml" not in r.stderr, r.stdout + r.stderr
