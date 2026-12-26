"""The plugin API (spec 60). No Qt: front-end parts are described by file paths only.

A plugin is a Python module or package that exposes a `Plugin` subclass (or an instance of one)
named `plugin` (folder plugins) or through the `fxt_journal.plugins` entry point (packages).
Every contribution is optional.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from pydantic import BaseModel

from ..sources.api import NativeSource, SourceError, SourceInstance, SourceType  # noqa: F401  (re-exported)

if TYPE_CHECKING:
    from ..core.panels import PanelType
    from ..core.strategy import Strategy

PLUGIN_API = 1      # bump on breaking changes to this module's contract


class QtRenderer(BaseModel):
    """How the Qt front end draws a panel type: a QML component with the panel properties
    `periodId`, `rowId`, `side`, `view`, `flickable`, `viewOnly` (see qt/qml/panels/PanelHost.qml)."""
    qml: Path


class Plugin:
    id: ClassVar[str]                         # unique, e.g. "acme-orderflow"
    name: ClassVar[str]
    version: ClassVar[str] = "0.1.0"
    api: ClassVar[int] = PLUGIN_API
    description: ClassVar[str] = ""
    requires: ClassVar[dict[str, str]] = {}   # other plugin id -> version spec, e.g. ">=0.3,<1"

    def panel_types(self) -> list[PanelType]:
        """Panel types other plugins' strategies may use (pass 2)."""
        return []

    def source_types(self) -> list[type[SourceType]]:
        """Data source types (pass 2, spec 31). The user creates named instances of them in settings."""
        return []

    def strategies(self) -> list[type[Strategy]]:
        """Strategies (pass 3). Their declared `panel_types` must exist by then."""
        return []

    def qt_renderers(self) -> dict[str, QtRenderer]:
        """Panel type id -> QML renderer (pass 4, Qt front end only)."""
        return {}

    def settings_model(self) -> type[BaseModel] | None:
        """Plugin-wide settings shown in the settings dialog (user and per-session scopes)."""
        return None
