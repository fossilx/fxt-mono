"""The list of keyboard shortcuts, opened from the app's menu."""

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
        yield d
        d.close()


# the text of the open dialogs, shadow roots included
OPEN = """(() => {
    const out = [];
    const look = root => { for (const e of root.querySelectorAll("*")) {
        if (e.getAttribute("role") === "dialog" && e.getClientRects().length) out.push(e.innerText);
        if (e.shadowRoot) look(e.shadowRoot);
    } };
    look(document);
    return out })()"""


def key(d, k, mod=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(d.shell.window, k, mod)
    d.wait(400)


def help_menu(d, letter):
    """Alt+F opens File, right goes to Help, and a letter picks the entry."""
    QTest.mouseMove(d.shell.window, QPoint(800, 940))           # a pointer resting on the menu bar would pick the menu
    key(d, Qt.Key.Key_F, Qt.KeyboardModifier.AltModifier)
    key(d, Qt.Key.Key_Right)
    key(d, letter)


def test_the_menu_opens_the_list_with_the_apps_own_shortcuts(app):
    assert app.js(OPEN) == []
    help_menu(app, Qt.Key.Key_K)
    help_menu(app, Qt.Key.Key_K)                                # a second time changes nothing
    shown = app.js(OPEN)
    assert len(shown) == 1
    for label in ("Enlarge chart", "Forward one step", "Play or pause"):
        assert label in shown[0]
    key(app, Qt.Key.Key_Escape)
    assert app.js(OPEN) == []


DRAWINGS = "JSON.stringify(fxtWorkspace.active.chart.drawings.toJSON()).split('hline').length"


def test_alt_h_still_draws_a_line(app):
    before = app.js(DRAWINGS)
    app.click(300, 200)
    key(app, Qt.Key.Key_H, Qt.KeyboardModifier.AltModifier)
    assert app.js(DRAWINGS) == before + 1
