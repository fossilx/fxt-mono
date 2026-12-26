from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtshell import AppInfo, SettingsSection, ShellApp, __version__


class DemoSettings(BaseModel):
    """Each field becomes a row in the settings dialog."""

    greeting: str = Field("Hello from fxt-shell", description="Shown at the top of the demo.")
    step: int = Field(1, ge=1, le=10, title="Counter step", description="How much each click adds.")
    accent: Literal["accent", "positive", "warning"] = Field(
        "accent", title="Bar color", json_schema_extra={"labels": {"accent": "Accent", "positive": "Green",
                                                                   "warning": "Yellow"}})
    show_swatches: bool = Field(True, description="List the current theme's colors.")


class Counter(QObject):
    """The app's own logic lives in objects like this one, exposed to QML by name."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._value = 0

    @Property(int, notify=changed)
    def value(self) -> int:
        return self._value

    @Slot(int)
    def add(self, step: int) -> None:
        self._value += step
        self.changed.emit()

    @Slot()
    def clear(self) -> None:
        self._value = 0
        self.changed.emit()


def build(argv: list[str] | None = None) -> ShellApp:
    shell = ShellApp(
        AppInfo(id="fxt-shell-demo", name="fxt-shell demo", version=__version__, width=1000, height=680,
                about="Shows what the shell provides. Copy it to start a new app."),
        content=Path(__file__).parent / "Demo.qml",
        sections=[SettingsSection("demo", "Demo", DemoSettings, "The demo's own settings.")],
        argv=argv,
    )
    shell.expose("counter", Counter())
    return shell


def main() -> int:
    return build().run()


if __name__ == "__main__":
    sys.exit(main())
