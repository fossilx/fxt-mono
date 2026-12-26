"""A mouse resting on a chart must not keep the page redrawing."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from fxtshell import AppInfo


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from driver import Driver

    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(AppInfo, "config_dir", property(lambda self: home / "config"))
        m.setattr(AppInfo, "data_dir", property(lambda self: home / "data"))
        d = Driver()
        d.ready()
        d.settle()
        d.js("""(window._changes = 0, new MutationObserver(m => _changes += m.length)
                 .observe(document.body, {subtree: true, childList: true, attributes: true}), 0)""")
        yield d
        d.close()


def frames_and_changes(d, ms):
    """What the window and the page did in that time."""
    frames = []
    d.js("(window._changes = 0)")
    count = d.shell.window.frameSwapped.connect(lambda: frames.append(1))
    d.wait(ms)
    d.shell.window.frameSwapped.disconnect(count)
    return len(frames), d.js("window._changes")


@pytest.mark.parametrize("button", [Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton])
def test_a_resting_mouse_leaves_the_page_alone(app, button):
    QTest.mouseMove(app.shell.window, QPoint(400, 280))
    app.wait(200)
    QTest.mouseClick(app.shell.window, button, Qt.KeyboardModifier.NoModifier, QPoint(400, 280))
    app.wait(1000)
    frames, changes = frames_and_changes(app, 2000)
    assert changes == 0 and frames < 8
    QTest.keyClick(app.shell.window, Qt.Key.Key_Escape)


def test_a_moving_mouse_still_reaches_the_charts(app):
    QTest.mouseMove(app.shell.window, QPoint(300, 280))
    app.wait(300)
    app.js("(window._changes = 0)")
    QTest.mouseMove(app.shell.window, QPoint(500, 280))
    app.wait(300)
    assert app.js("window._changes") > 0
