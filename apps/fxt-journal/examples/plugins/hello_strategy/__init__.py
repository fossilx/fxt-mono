"""A minimal folder plugin (spec 60): one strategy using the bundled chart panel.

Copy this folder into the plugins folder (Settings → Plugins → Open plugins folder) and restart.
"""

from datetime import date, timedelta

from pydantic import BaseModel, Field

from fxt_journal.core.data import Interval
from fxt_journal.core.model import Period, TimeRange
from fxt_journal.core.panels import chart_spec_state
from fxt_journal.core.periods import forex_weeks, week_id
from fxt_journal.core.strategy import PanelRow, PanelSpec, Strategy
from fxt_journal.plugins import Plugin


class HelloParams(BaseModel):
    symbol: str = "EURUSD"
    first_week: date = date(2024, 1, 8)
    weeks: int = Field(10, ge=1, le=200)
    data_seed: int | None = 1


class HelloStrategy(Strategy):
    id = "hello_week"
    version = 1
    name = "Hello week (example plugin)"
    description = "One 1H chart per week; reveal the next week."
    Params = HelloParams
    panel_types = ("chart",)

    def periods(self, params: HelloParams) -> list[Period]:
        weeks = forex_weeks(params.first_week, params.first_week + timedelta(weeks=params.weeks))
        return [Period(id=week_id(w), label=f"Week of {w.start:%d %b %Y}", analysis=w,
                       reveal=TimeRange(start=w.end, end=n.end)) for w, n in zip(weeks, weeks[1:])]

    def rows(self, params: HelloParams, period: Period) -> list[PanelRow]:
        c = period.cutoff
        return [PanelRow(
            id="h1", title=f"{params.symbol} 1H",
            analysis=PanelSpec(type="chart", state=chart_spec_state(
                params.symbol, Interval.H1, c - timedelta(weeks=2), c, data_seed=params.data_seed)),
            reveal=PanelSpec(type="chart", state=chart_spec_state(
                params.symbol, Interval.H1, c - timedelta(days=3), period.reveal.end, data_seed=params.data_seed)),
        )]


class HelloPlugin(Plugin):
    id = "hello-strategy"
    name = "Hello strategy"
    version = "0.1.0"
    description = "Example folder plugin with one strategy."
    requires = {"core-panels": ">=1.0"}

    def strategies(self):
        return [HelloStrategy]


plugin = HelloPlugin()
