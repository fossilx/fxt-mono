from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fxtshell import AppInfo, ShellApp

from .. import ChartModel, ChartSpec, IndicatorSpec, ReplayFeed, StartLayout, __version__
from ..core.source import BarSource
from ..qt import QML_DIR
from .ideas import Ideas
from .player import Player
from .synthetic import SyntheticSource

FIRST_CURSOR = int(datetime(2025, 3, 12, 12, 0, tzinfo=timezone.utc).timestamp())
START = StartLayout(2, 2, (
    ChartSpec("EURUSD", "60", (IndicatorSpec("bbands"),
                               IndicatorSpec("bbands", {"length": 50, "mult": 2.5, "color": "#f0b429"}),
                               IndicatorSpec("rsi"))),
    ChartSpec("EURUSD", "15", (IndicatorSpec("ema", {"length": 50}),)),
    ChartSpec("GBPUSD", "240", (IndicatorSpec("macd"),)),
    ChartSpec("USDJPY", "1D", (IndicatorSpec("donchian"),)),
))


def _read(path: Path) -> dict:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def build(argv: list[str] | None = None, source: BarSource | None = None) -> ShellApp:
    shell = ShellApp(
        AppInfo(id="fxt-charts-demo", name="fxt-charts demo", version=__version__, width=1600, height=1000,
                about="Charts: Vela by LuxAlgo (Apache 2.0), velacharts.dev"),
        content=Path(__file__).parent / "Demo.qml", web_engine=True, qml_paths=[QML_DIR], argv=argv,
    )
    state_file = shell.info.data_dir / "demo.json"
    saved = _read(state_file)
    cursor = saved.get("cursor")
    feed = ReplayFeed(source or SyntheticSource(), cursor if isinstance(cursor, int) else FIRST_CURSOR)
    charts = ChartModel(feed, layout=saved.get("layout"), start=START)
    player = Player(feed, charts)
    ideas = Ideas(feed, charts)
    charts.add_shortcut("shift+arrowright", "Forward one step", player.stepForward, "Replay")
    charts.add_shortcut("shift+arrowleft", "Back one step", player.stepBack, "Replay")
    charts.add_shortcut("shift+arrowdown", "Play or pause", player.togglePlay, "Replay")
    for name, value in {"charts": charts, "player": player, "ideas": ideas, "sourceName": feed.name}.items():
        shell.expose(name, value)

    def save() -> None:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({"cursor": feed.cursor, "layout": charts.service.layout}), encoding="utf-8")

    charts.layoutChanged.connect(lambda _layout: save())
    shell.on_quit(save)
    return shell
