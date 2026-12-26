"""The desktop app: a ChartService behind one web view, inside the shared shell."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fxtshell import AppInfo, ShellApp
from PySide6.QtCore import QUrl

from .. import __version__
from ..core.feed import ReplayFeed
from ..core.source import BarSource
from ..core.synthetic import SyntheticSource
from ..service import ChartService
from .bridge import ChartsBridge

HERE = Path(__file__).parent
WEB_PAGE = HERE.parent / "assets" / "web" / "index.html"
FIRST_CURSOR = int(datetime(2025, 3, 12, 12, 0, tzinfo=timezone.utc).timestamp())


def _load_cursor(path: Path) -> int:
    try:
        return int(json.loads(path.read_text(encoding="utf-8"))["cursor"])
    except (OSError, ValueError, KeyError, TypeError):
        return FIRST_CURSOR


def build(argv: list[str] | None = None, source: BarSource | None = None) -> ShellApp:
    shell = ShellApp(
        AppInfo(id="fxt-charts", name="fxt-charts", version=__version__, width=1600, height=1000,
                about="Charts: Vela by LuxAlgo (Apache 2.0), velacharts.dev"),
        content=HERE / "qml" / "Charts.qml", web_engine=True, argv=argv,
    )
    data = shell.info.data_dir
    feed = ReplayFeed(source or SyntheticSource(), _load_cursor(data / "replay.json"))
    bridge = ChartsBridge(ChartService(feed, data / "workspace.json"), shell.theme)
    shell.expose("charts", bridge)
    shell.expose("chartPageUrl", QUrl.fromLocalFile(str(WEB_PAGE)))

    def save_cursor() -> None:
        data.mkdir(parents=True, exist_ok=True)
        (data / "replay.json").write_text(json.dumps({"cursor": feed.cursor}), encoding="utf-8")

    shell.on_quit(save_cursor)
    return shell
