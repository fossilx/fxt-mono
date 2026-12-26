"""Who the app is: decides its folders, window title and About text. No Qt."""

from __future__ import annotations

from pathlib import Path

from platformdirs import user_config_path, user_data_path
from pydantic import BaseModel, Field


class AppInfo(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")    # folder name: ~/.config/<id>, ~/.local/share/<id>
    name: str                                           # shown in the title bar
    version: str = "0.0.0"
    about: str = ""                                     # extra lines for Settings -> About (licenses)
    width: int = 1400                                   # window size on the first run
    height: int = 900

    @property
    def config_dir(self) -> Path:
        return user_config_path(self.id, appauthor=False)

    @property
    def data_dir(self) -> Path:
        return user_data_path(self.id, appauthor=False)
