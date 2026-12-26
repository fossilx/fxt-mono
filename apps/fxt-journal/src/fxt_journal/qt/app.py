"""Qt/QML front end entry point."""

from __future__ import annotations

import os
import sys
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QtMsgType, Qt, QUrl, qInstallMessageHandler
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWebEngineQuick import QtWebEngineQuick

from ..app.service import JournalService
from ..sources import SecretStore, SourceRegistry
from ..app.store import SqliteStore
from ..settings import SettingsStore, config_dir, data_dir
from .settings_bridge import AppUserSettings, SettingsBridge
from .icons_bridge import IconsBridge
from .sources_bridge import SourcesBridge
from ..icons import icon_registry
from ..themes import ThemeRegistry
from . import markdown  # noqa: F401  (registers MarkdownHighlighter for `import FxtJournal`)
from ..plugins import load_plugins
from .bridges import AppBridge, PlatformBridge, PluginsBridge, SessionBridge, ThemeBridge
from .notes_render import MarkdownBridge


def _assets_dir() -> Path:
    return Path(str(resources.files("fxt_journal") / "assets"))


def _register_fonts(fonts_dir: Path) -> None:
    for ttf in sorted(fonts_dir.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(ttf))


# Known-harmless warnings printed by Qt itself (not by this app), filtered from the console.
_IGNORED_MESSAGES = (
    "QWebEngineDesktopMediaRequest is neither a default constructible QObject",
    "You should not use it as a QML type.",
)


def _message_handler(mode: QtMsgType, context, message: str) -> None:
    if any(m in message for m in _IGNORED_MESSAGES):
        return
    where = f" ({context.file}:{context.line})" if context.file else ""
    print(f"{message}{where}", file=sys.stderr)


def build(argv: list[str] | None = None):
    """Create the application and load the UI; returns (app, engine). Used by main() and tools."""
    argv = list(sys.argv if argv is None else argv)
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"        # fully custom look on every platform
    qInstallMessageHandler(_message_handler)
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    QtWebEngineQuick.initialize()
    app = QGuiApplication(argv)
    app.setApplicationName("fxt-journal")
    app.setOrganizationName("fxt-journal")

    assets = _assets_dir()
    _register_fonts(assets / "fonts")
    families = sorted(set(QFontDatabase.families()))

    store = SettingsStore()
    settings = store.load()
    user_themes = config_dir() / "themes"
    user_themes.mkdir(parents=True, exist_ok=True)
    registry = ThemeRegistry(user_themes)

    theme = ThemeBridge(registry, settings, set(families))
    app_bridge = AppBridge(store, settings, theme, families, user_themes)
    app_bridge.set_startup_chrome(settings.native_title_bar, settings.window_effects)
    platform = PlatformBridge(settings)
    app_bridge.set_platform(platform)
    # Plugins load first, in passes (spec 60): panel types, strategies, then QML renderers.
    plugin_manager = load_plugins(disabled=set(settings.disabled_plugins))
    plugin_warnings = [f"Plugin '{st.name}': {st.reason}" for st in plugin_manager.statuses() if st.state == "error"]
    # Data source instances (spec 31): types come from plugins, so this follows load_plugins.
    sources = SourceRegistry(instances=settings.data_sources, secrets=SecretStore(fallback=config_dir() / "secrets.json"),
                             default=settings.default_source)
    service = JournalService(store=SqliteStore(data_dir() / "sessions"),
                             user_settings=AppUserSettings(settings, store), sources=sources)
    session = SessionBridge(service)
    sources_bridge = SourcesBridge(service, settings, store, session)
    prefs = SettingsBridge(settings, store, app_bridge, theme, platform, session, service, families)

    # Rounded corners and the shadow need a window surface with an alpha channel. Without it the
    # transparent margin is undefined on GPU backends (square corners showing, flicker on resize).
    alpha_buffer = not settings.native_title_bar and settings.window_effects
    if alpha_buffer:
        QQuickWindow.setDefaultAlphaBuffer(True)

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("theme", theme)
    ctx.setContextProperty("app", app_bridge)
    ctx.setContextProperty("session", session)
    ctx.setContextProperty("platform", platform)
    md_bridge = MarkdownBridge(theme, session)
    ctx.setContextProperty("markdown", md_bridge)
    plugins_bridge = PluginsBridge(plugin_manager, settings, store)
    ctx.setContextProperty("plugins", plugins_bridge)
    ctx.setContextProperty("prefs", prefs)
    ctx.setContextProperty("sources", sources_bridge)
    icon_reg = icon_registry(IconsBridge.folder_path())
    icons_bridge = IconsBridge(icon_reg, settings, store)
    ctx.setContextProperty("icons", icons_bridge)
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(assets) + "/").toString())
    ctx.setContextProperty("alphaBuffer", alpha_buffer)
    ctx.setContextProperty("startupNativeTitleBar", settings.native_title_bar)
    ctx.setContextProperty("initialGeometry", settings.window.model_dump())
    ctx.setContextProperty("startupWarnings", [w for w in (store.warning,) if w] + registry.warnings
                            + plugin_warnings + [f"Icons: {p}" for p in icon_reg.problems])

    qml_dir = Path(__file__).parent / "qml"
    engine.addImportPath(str(qml_dir))
    engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
    # keep bridges alive for the app's lifetime
    app._bridges = (theme, app_bridge, session, platform)  # type: ignore[attr-defined]
    app._markdown = md_bridge  # type: ignore[attr-defined]
    app._plugins = plugins_bridge  # type: ignore[attr-defined]
    app._prefs = prefs  # type: ignore[attr-defined]
    app._sources = sources_bridge  # type: ignore[attr-defined]
    app._icons = icons_bridge  # type: ignore[attr-defined]
    return app, engine


def main(argv: list[str] | None = None) -> int:
    app, engine = build(argv)
    if not engine.rootObjects():
        return 1
    code = app.exec()
    shutdown(app, engine)
    return code


def shutdown(app, engine) -> None:
    """Destroy the QML engine (and its windows) while the bridges it binds to are still alive.

    `del engine` is not enough: any stray Python reference (e.g. a frame kept alive by a caught
    exception's traceback) keeps the engine until interpreter exit, when Python frees objects in
    no particular order. Bridges then die first, their context properties turn null, and every
    live binding logs "Cannot read property ... of null". Deleting the C++ object directly makes
    the order explicit: QML first, then the bridges.
    """
    import shiboken6
    if shiboken6.isValid(engine):
        shiboken6.delete(engine)
    for name in ("_bridges", "_markdown", "_plugins", "_prefs", "_sources", "_icons"):
        if hasattr(app, name):
            delattr(app, name)
