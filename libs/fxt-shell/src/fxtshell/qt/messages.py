"""`messages`: what the app told the user, for the panel above the status bar."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ..settings import ShellSettings

LEVELS = ("info", "warning", "error")
MOST = 2000                                       # the oldest ones go


@dataclass(frozen=True, slots=True)
class Message:
    at: datetime
    level: str
    text: str

    @property
    def time(self) -> str:
        return f"{self.at:%H:%M:%S}"


class MessageLog(QAbstractListModel):
    """Python: `shell.messages.add("Saved")`. QML: `messages.add(text, level)`, or `win.toast(text, level)` to
    show it for a moment as well. Only from the main thread."""

    unreadChanged = Signal()
    openChanged = Signal()
    heightChanged = Signal()
    countChanged = Signal()

    _ROLES = {Qt.ItemDataRole.UserRole + n: name for n, name in enumerate(("time", "level", "text"))}

    def __init__(self, settings: ShellSettings):
        super().__init__()
        self._settings = settings
        self._items: list[Message] = []
        self._unread = 0

    @property
    def items(self) -> list[Message]:
        return list(self._items)

    @Slot(str)
    @Slot(str, str)
    def add(self, text: str, level: str = "info") -> None:
        if not (text := text.strip()):
            return
        if len(self._items) >= MOST:
            self.beginRemoveRows(QModelIndex(), 0, 0)
            del self._items[0]
            self.endRemoveRows()
        n = len(self._items)
        self.beginInsertRows(QModelIndex(), n, n)
        self._items.append(Message(datetime.now(), level if level in LEVELS else "info", text))
        self.endInsertRows()
        self.countChanged.emit()
        if not self.open:
            self._set_unread(self._unread + 1)

    @Slot()
    def clear(self) -> None:
        self.beginResetModel()
        self._items.clear()
        self.endResetModel()
        self.countChanged.emit()
        self._set_unread(0)

    @Slot()
    def copy(self) -> None:
        """All of them, to the clipboard."""
        QGuiApplication.clipboard().setText("\n".join(f"{m.at:%Y-%m-%d} {m.time}  {m.level:<7}  {m.text}" for m in self._items))

    def _set_unread(self, count: int) -> None:
        if count != self._unread:
            self._unread = count
            self.unreadChanged.emit()

    # ---- the panel

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._items)

    @Property(int, notify=unreadChanged)
    def unread(self) -> int:
        """How many came since the panel was closed."""
        return self._unread

    @Property(bool, notify=openChanged)
    def open(self) -> bool:
        return self._settings.console_open

    @open.setter
    def open(self, value: bool) -> None:
        if value != self._settings.console_open:
            self._settings.console_open = value
            self.openChanged.emit()
            self._set_unread(0)

    @Property(int, notify=heightChanged)
    def height(self) -> int:
        return self._settings.console_height

    @height.setter
    def height(self, value: int) -> None:
        value = max(80, min(1000, value))
        if value != self._settings.console_height:
            self._settings.console_height = value
            self.heightChanged.emit()

    # ---- as a list model

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        name = self._ROLES.get(role)
        return getattr(self._items[index.row()], name) if name and index.isValid() else None

    def roleNames(self) -> dict[int, QByteArray]:
        return {role: QByteArray(name.encode()) for role, name in self._ROLES.items()}
