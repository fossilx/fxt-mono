"""ShellApp: builds the window around an app's QML content."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import Any

import shiboken6
from pydantic import BaseModel
from PySide6.QtCore import QCoreApplication, QObject, Qt, QtMsgType, QUrl, qInstallMessageHandler
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

from ..app_info import AppInfo
from ..settings import SettingsStore, ShellSettings, WindowGeometry
from ..settings.builtin import BUILTIN_IDS
from ..settings.schema import SettingsSection
from ..themes import ThemeRegistry
from .bridges import WEB_FLAGS, WEB_NO_GPU, AppBridge, PlatformBridge, PrefsBridge, ThemeBridge
from .messages import MessageLog

QML_DIR = Path(__file__).parent / "qml"
RESERVED = frozenset({"theme", "app", "platform", "prefs", "messages", "alphaBuffer", "startupNativeTitleBar",
                      "initialGeometry", "startupWarnings", "contentUrl", "win"})

# Known-harmless warnings printed by Qt itself, filtered from the console.
_IGNORED_MESSAGES = (
    "QWebEngineDesktopMediaRequest is neither a default constructible QObject",
    "You should not use it as a QML type.",
)


def _message_handler(mode: QtMsgType, context, message: str) -> None:
    if any(m in message for m in _IGNORED_MESSAGES):
        return
    where = f" ({context.file}:{context.line})" if context.file else ""
    print(f"{message}{where}", file=sys.stderr)


class ShellApp:
    """One desktop app: `ShellApp(info, content=Path("Main.qml")).run()`.

    `sections`    settings models, shown in the settings dialog and saved for you
    `web_engine`  set True if the content uses a WebEngineView (needs the full `pyside6` package)

    `qml_paths`   folders holding other libraries' QML modules, so the content can import them

    Bridges need a running QGuiApplication, so add them after constructing the ShellApp:

        shell = ShellApp(info, content=...)
        shell.expose("charts", ChartsBridge())     # QML sees `charts`
        sys.exit(shell.run())
    """

    def __init__(self, info: AppInfo, content: Path, *, sections: Sequence[SettingsSection] = (),
                 web_engine: bool = False, qml_paths: Sequence[Path] = (), argv: Sequence[str] | None = None):
        clash = [s.id for s in sections if s.id in BUILTIN_IDS or s.id == "about"]
        if clash:
            raise ValueError(f"settings section id already used by the shell: {', '.join(clash)}")
        self.info = info
        self.content = Path(content).resolve()
        self.qml_paths = [Path(p).resolve() for p in qml_paths]
        self.engine: QQmlApplicationEngine | None = None
        self._exposed: dict[str, Any] = {}
        self._on_quit: list[Callable[[], None]] = []

        os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"        # fully custom look on every platform
        qInstallMessageHandler(_message_handler)
        # Menus are drawn by the app so they follow its theme (and fit in the title bar).
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuBar)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuWindows)
        self.store = SettingsStore(info.config_dir / "settings.json")
        self.settings = self.store.load() or ShellSettings(
            window=WindowGeometry(width=info.width, height=info.height))

        running = QGuiApplication.instance()                   # a second ShellApp in one process (tests)
        if web_engine and running is None:
            from PySide6.QtWebEngineQuick import QtWebEngineQuick
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
            # Chromium reads its flags once, when the first web view starts.
            flags = os.environ.get(WEB_FLAGS, "").split()
            if not self.settings.web_gpu and WEB_NO_GPU not in flags:
                os.environ[WEB_FLAGS] = " ".join([*flags, WEB_NO_GPU])
            QtWebEngineQuick.initialize()
        self.qt = running or QGuiApplication(list(sys.argv if argv is None else argv))
        self.qt.setApplicationName(info.id)
        self.qt.setApplicationDisplayName(info.name)
        self.qt.setOrganizationName(info.id)
        self.qt.setDesktopFileName(info.id)

        for ttf in sorted(self.fonts_dir().glob("*.ttf")):
            QFontDatabase.addApplicationFont(str(ttf))
        families = sorted(set(QFontDatabase.families()))

        theme_dir = info.config_dir / "themes"
        registry = ThemeRegistry(theme_dir)
        self.warnings = [w for w in (self.store.warning,) if w] + registry.warnings

        self.theme = ThemeBridge(registry, self.settings, set(families))
        self.messages = MessageLog(self.settings)
        self.platform = PlatformBridge(self.settings)
        self.app = AppBridge(info, self.store, self.settings, theme_dir)
        self.prefs = PrefsBridge(self.settings, self.app, self.theme, self.platform, families, list(sections),
                                 web_engine)

    @staticmethod
    def fonts_dir() -> Path:
        """The bundled fonts, for a web view that wants the same ones."""
        return Path(str(resources.files("fxtshell") / "assets" / "fonts"))

    # ------------------------------------------------------------------ for the app

    def expose(self, name: str, value: Any) -> None:
        """Make a QObject or plain value visible to QML under `name`. Call before load()."""
        if name in RESERVED:
            raise ValueError(f"'{name}' is used by the shell")
        if self.engine is not None:
            raise RuntimeError("expose() must be called before load()")
        self._exposed[name] = value

    def section(self, section_id: str) -> BaseModel:
        """The current values of one of the app's settings sections."""
        return self.prefs.values_of(section_id)

    def on_quit(self, callback: Callable[[], None]) -> None:
        """Run `callback` after the event loop ends, while the window still exists."""
        self._on_quit.append(callback)

    @property
    def window(self) -> QQuickWindow | None:
        roots = self.engine.rootObjects() if self.engine else []
        return shiboken6.wrapInstance(shiboken6.getCppPointer(roots[0])[0], QQuickWindow) if roots else None

    # ------------------------------------------------------------------ running

    def load(self) -> bool:
        """Create the window; False when the QML failed to load (errors go to stderr)."""
        s = self.settings
        # Rounded corners and the shadow need a window surface with an alpha channel. Without it the
        # transparent margin is undefined on GPU backends (square corners showing, flicker on resize).
        alpha_buffer = not s.native_title_bar and s.window_effects
        if alpha_buffer:
            QQuickWindow.setDefaultAlphaBuffer(True)

        self.engine = QQmlApplicationEngine()
        self.engine.addImportPath(str(QML_DIR))              # `import FxtShell`
        for path in self.qml_paths:
            self.engine.addImportPath(str(path))
        ctx = self.engine.rootContext()
        for name, value in {
            "theme": self.theme, "platform": self.platform, "app": self.app, "prefs": self.prefs,
            "messages": self.messages,
            "alphaBuffer": alpha_buffer,
            "startupNativeTitleBar": s.native_title_bar,
            "initialGeometry": s.window.model_dump(),
            "startupWarnings": self.warnings,
            "contentUrl": QUrl.fromLocalFile(str(self.content)),
            **self._exposed,
        }.items():
            ctx.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(QML_DIR / "FxtShell" / "ShellWindow.qml")))
        return bool(self.engine.rootObjects())

    def run(self) -> int:
        if self.engine is None and not self.load():
            return 1
        code = self.qt.exec()
        self.shutdown()
        return code

    def shutdown(self) -> None:
        """Destroy the QML engine (and its windows) while the bridges it binds to are still alive.

        `del engine` is not enough: any stray Python reference keeps the engine until interpreter
        exit, when objects are freed in no particular order. Bridges then die first, their context
        properties turn null, and every live binding logs "Cannot read property ... of null".
        """
        for callback in self._on_quit:
            callback()
        self._on_quit.clear()
        self.app.flush()
        if self.engine is not None and shiboken6.isValid(self.engine):
            shiboken6.delete(self.engine)
        self.engine = None
        for value in self._exposed.values():
            if isinstance(value, QObject) and shiboken6.isValid(value) and value.parent() is None:
                value.deleteLater()
        self._exposed.clear()
