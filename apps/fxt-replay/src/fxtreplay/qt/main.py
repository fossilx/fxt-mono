from __future__ import annotations

from pathlib import Path

from fxtcharts.qt import QML_DIR as CHARTS_QML
from fxtshell import AppInfo, ShellApp

from .. import __version__
from ..app import ReplayApp
from .home import HomeBridge


def build(argv: list[str] | None = None) -> ShellApp:
    info = AppInfo(id="fxt-replay", name="fxt-replay", version=__version__, width=1600, height=1000,
                   about="Charts: Vela by LuxAlgo (Apache 2.0), velacharts.dev")
    shell = ShellApp(info, content=Path(__file__).parent / "qml" / "Main.qml", web_engine=True,
                     qml_paths=[CHARTS_QML], argv=argv)
    home = HomeBridge(ReplayApp(info.config_dir, info.data_dir))
    shell.expose("home", home)
    shell.on_quit(home.shut)
    return shell
