# fxt-shell: notes for Claude

Shared application shell. Depends on nothing else in this repo; never import an app from here.

```
src/fxtshell/
    app_info.py   AppInfo: id, name, folders            (no Qt)
    themes/       theme files, `extends`, `@token`      (no Qt)
    settings/     saved settings, generated form fields (no Qt)
    qt/app.py     ShellApp: builds and runs the window
    qt/bridges.py `theme`, `platform`, `app`, `prefs`
    qt/messages.py `messages`: the list behind the panel above the status bar
    qt/qml/FxtShell/  the QML module apps import (add new files to `qmldir`)
    demo/         example app
```

- Nothing outside `qt/` and `demo/` may import PySide6 (a test checks).
- Keep app-specific things out: an app adds content through the hooks in `ShellWindow.qml`, `expose()`
  and settings sections.
- Icons are vector paths in `Icon.qml`; never font glyphs or emoji.
- Shutdown order matters: see `ShellApp.shutdown`.
- 4-space indentation everywhere (Python, QML, JS).
