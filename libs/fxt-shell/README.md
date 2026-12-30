# fxt-shell

The window the fxt desktop apps share: title bar, status bar, themes, fonts, settings dialog and a
set of themed controls. It was copied out of `fxt-journal`, which still has its own version.

```bash
pixi install
pixi run demo       # a small app built on the shell
pixi run test
```

## Making an app

The demo (`src/fxtshell/demo/`) is meant to be copied. The Python side:

```python
import sys
from pathlib import Path

from pydantic import BaseModel, Field
from fxtshell import AppInfo, SettingsSection, ShellApp


class MySettings(BaseModel):
    rows: int = Field(20, ge=1, le=200, description="Rows per page.")


shell = ShellApp(
    AppInfo(id="my-app", name="My app", version="0.1.0"),
    content=Path(__file__).parent / "Main.qml",
    sections=[SettingsSection("my-app", "My app", MySettings)],
    # web_engine=True,              # if the content has a WebEngineView (add `pyside6` to your deps)
)
shell.expose("bridge", MyBridge())  # a QObject; QML sees it as `bridge`
sys.exit(shell.run())
```

And the QML, loaded into the middle of the window:

```qml
import QtQuick
import FxtShell

Item {
    property string windowTitle: "Overview"                     // optional hooks, see ShellWindow.qml
    property Component titleBarContent: AppLabel { text: "…" }
    property Component statusBarContent: AppLabel { text: "…" }

    AppButton {
        text: "Rows: " + prefs.values["my-app"].rows            // follows the settings dialog
        onClicked: win.toast("Hello")
    }
}
```

## QML from other libraries

Pass the folder that holds the library's QML module, and import it as usual:

```python
from fxtcharts.qt import QML_DIR

shell = ShellApp(info, content=..., qml_paths=[QML_DIR], web_engine=True)    # QML: import FxtCharts
```

## Web views

With `web_engine=True`, web content is put together without the graphics card (Chromium's
`--disable-gpu-compositing`). With it, older frames flashed up on at least one Linux machine. Users can
turn it on under Settings > Window. Other Chromium flags still work through `QTWEBENGINE_CHROMIUM_FLAGS`.

## Application menu

Optional: an app gets one by adding `appMenu` to its root item. It sits in the title bar, or in a row
of its own when the system's title bar is used.

```qml
property Component appMenu: AppMenuBar {
    AppMenu {
        title: "&File"
        Action { text: "&Open…"; shortcut: "Ctrl+O"; onTriggered: bridge.open() }
        AppMenuSeparator {}
        AppMenuItem { action: win.actions.preferences }
        AppMenuItem { action: win.actions.quit }
    }
}
```

`&` marks the letter used with Alt. The shell provides `win.actions.preferences` (Ctrl+,), `theme`,
`messages` (Ctrl+J), `fullScreen` (F11), `about` and `quit` (Ctrl+Q); their shortcuts work even without a menu. The demo
also shows a nested menu, a check mark and a disabled entry.

## Messages

`win.toast(text)` shows a message for a moment and keeps it in a panel above the status bar. The user opens it
with Ctrl+J, the button in the status bar, or `win.actions.messages` in a menu. A level, `"warning"` or
`"error"`, colors it. `messages.add(text)` in QML, or `shell.messages.add(text)` in Python, only adds it to the
panel.

## What QML can use

| name       | what                                                                             |
|------------|----------------------------------------------------------------------------------|
| `theme`    | `theme.c.<color>`, `theme.chart.<color>`, `theme.radius.*`, `theme.fonts.*`      |
| `prefs`    | `prefs.values.<section>.<key>`: your settings, kept up to date                   |
| `messages` | `messages.add(text, level)`, and what the panel needs                             |
| `win`      | `win.toast(text, level)`, `win.openSettings(section)`, `win.actions.*`                  |
| `platform` | OS and desktop decisions; components never test the OS themselves                |
| `app`      | name, version, restart                                                           |

`import FxtShell` gives `AppButton`, `AppComboBox`, `AppLabel`, `AppSpinBox`, `AppSwitch`,
`AppTextField`, `Icon`, `IconButton`, `Modal`, and `AppMenuBar`, `AppMenu`, `AppMenuItem` and
`AppMenuSeparator`.

In Python, `shell.section("my-app")` returns your settings model, and
`shell.prefs.sectionChanged` fires with the section id when one changes.

## Files

Each app keeps its own folder, named after `AppInfo.id` (on Linux `~/.config/<id>/`): `settings.json`
and `themes/`, where users can drop theme JSON files (`extends` and `@token` references work).

## Licenses

Inter and Fira Code: SIL Open Font License 1.1 (`src/fxtshell/assets/fonts/OFL-*.txt`).
