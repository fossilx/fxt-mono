"""`icons`: icon sets for chart markers (spec 07) — search, SVG text, recent icons."""

from __future__ import annotations

import base64
import json

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from ..icons import IconRegistry
from ..settings import AppSettings, SettingsStore, config_dir

RECENT_MAX = 24


class IconsBridge(QObject):
    recentChanged = Signal()

    def __init__(self, registry: IconRegistry, settings: AppSettings, store: SettingsStore):
        super().__init__()
        self._reg = registry
        self._settings = settings
        self._store = store

    @staticmethod
    def folder_path():
        return config_dir() / "icons"

    @Property(str, constant=True)
    def folder(self) -> str:
        return str(self.folder_path())

    @Slot()
    def openFolder(self) -> None:
        self.folder_path().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder_path())))

    @Property("QVariantList", constant=True)
    def sets(self) -> list:
        return self._reg.info()

    @Slot(str, str, result=str)
    def dataUrl(self, icon_id: str, color: str) -> str:
        svg = self._reg.svg(icon_id, color or "currentColor", 48)
        if not svg:
            return ""
        return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()

    @Slot(str, result=str)
    def svgMap(self, ids_json: str) -> str:
        """{id: svg} with `currentColor` kept (the chart page colours each marker)."""
        return json.dumps({i: self._reg.svg(i) for i in json.loads(ids_json) if self._reg.get(i)})

    @Slot(str, str, int, result="QVariantList")
    def search(self, query: str, prefix: str, limit: int) -> list:
        return self._reg.search(query, prefix, limit or 240)

    @Property("QVariantList", notify=recentChanged)
    def recent(self) -> list:
        return [i for i in self._settings.recent_icons if self._reg.get(i)]

    @Slot(str)
    def pushRecent(self, icon_id: str) -> None:
        items = [icon_id] + [i for i in self._settings.recent_icons if i != icon_id]
        self._settings.recent_icons = items[:RECENT_MAX]
        self._store.save(self._settings)
        self.recentChanged.emit()
