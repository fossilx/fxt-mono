"""fxt-shell: the application shell shared by the fxt desktop apps.

Window, title bar, status bar, themes, fonts and a settings dialog. An app supplies one QML file
for its content and, if it wants, settings models and bridge objects.
"""

from .app_info import AppInfo
from .settings.schema import SettingsSection

__version__ = "0.1.0"
__all__ = ["AppInfo", "SettingsSection", "ShellApp", "__version__"]


def __getattr__(name: str):
    # Imported on demand so `themes` and `settings` stay usable without Qt.
    if name == "ShellApp":
        from .qt.app import ShellApp
        return ShellApp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
