"""Weekly Random: analyze a forex week of random (synthetic) data, reveal the following week."""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..core.data import Interval
from ..core.model import Period, Side, TimeRange
from ..core.data import DataView
from ..core.panels import TableColumn, TableData, TimeMarker, chart_spec_state
from ..core.periods import forex_weeks, week_id, week_monday
from ..core.pages import AnalysisPage, PeriodPages, SummaryGrid, SummaryPage
from ..core.strategy import PanelRow, PanelSpec, Strategy


class WeeklyRandomParams(BaseModel):
    symbol: str = Field("EURUSD", title="Symbol")
    bar_interval: Literal["1H", "4H"] = Field("4H", title="Bar interval")
    lookback_weeks: int = Field(8, ge=1, le=104, title="Lookback (weeks)")
    first_week: date = Field(date(2023, 1, 2), title="First week")
    last_week: date = Field(date(2024, 12, 23), title="Last week")
    data_seed: int | None = Field(
        None, ge=0, le=2**31 - 1, title="Data seed",
        description="Synthetic data only (real sources ignore it). Blank picks one at random. It's saved with "
                    "the session, so the data never changes; enter the same number to get the same data in another session.")

    @model_validator(mode="after")
    def _range(self) -> WeeklyRandomParams:
        if self.last_week < self.first_week:
            raise ValueError("last week must not be before first week")
        return self


def _scale(label: str):
    return Field(None, gt=0, le=200, title=f"{label} pixels per pip", json_schema_extra={
        "step": 0.1, "decimals": 2, "unit": "px/pip", "null_label": "Auto", "group": "Price scale"},
        description=f"Height of one pip on the {label} chart. Auto fits the visible bars.")


class WeeklyRandomSettings(BaseModel):
    """A fixed price scale keeps one pip at the same height on every week's charts, so the size of
    moves can be compared at a glance. Ctrl+wheel over a chart's price axis adjusts it for the open
    session; Ctrl+double-click there goes back to your user setting."""

    px_per_pip_daily: float | None = _scale("Daily")
    px_per_pip_main: float | None = _scale("Main (1H/4H)")
    px_per_pip_h1: float | None = _scale("1H")
    px_per_pip_m15: float | None = _scale("15M")


class WeeklyRandom(Strategy):
    id = "weekly_random"
    aliases = ("weekly_review",)          # earlier name; sessions created with it still open
    panel_types = ("chart", "table")
    version = 2                           # 2: pages (higher timeframes, execution) and a summary
    name = "Weekly Random"
    description = "Analyze a forex week, then reveal the following week."
    Params = WeeklyRandomParams
    Settings = WeeklyRandomSettings

    def setting_bindings(self, row: PanelRow, side: Side) -> dict[str, str]:
        if row.id in ("daily", "main", "h1", "m15"):
            return {"px_per_pip": f"px_per_pip_{row.id}"}
        return {}

    def prepare_params(self, params: WeeklyRandomParams) -> WeeklyRandomParams:
        if params.data_seed is None:
            return params.model_copy(update={"data_seed": random.SystemRandom().randrange(1, 1_000_000)})
        return params

    def periods(self, params: WeeklyRandomParams) -> list[Period]:
        # one extra week at the end provides the last period's reveal window
        weeks = forex_weeks(params.first_week, params.last_week + timedelta(days=7))
        periods = []
        for week, nxt in zip(weeks, weeks[1:]):
            periods.append(Period(
                id=week_id(week),
                label=f"Week of {week_monday(week):%d %b %Y}",
                analysis=week,
                reveal=TimeRange(start=week.end, end=nxt.end),
            ))
        return periods

    def pages(self, params: WeeklyRandomParams, period: Period) -> PeriodPages:
        cutoff = period.cutoff
        interval = Interval(params.bar_interval)
        seed = params.data_seed
        sym = params.symbol
        marker = [TimeMarker(time=cutoff, label="cutoff")]

        def chart(iv: Interval, start, end, reveal: bool = False) -> PanelSpec:
            extra = {"markers": marker, "shade": [period.reveal]} if reveal else {}
            return PanelSpec(type="chart", state=chart_spec_state(sym, iv, start, end, data_seed=seed, **extra))

        context = [
            PanelRow(
                id="daily", title=f"{sym} daily",
                analysis=chart(Interval.D1, cutoff - timedelta(weeks=52), cutoff),
                default_height=300,
                analysis_prompt="Where are we in the bigger picture?",
            ),
            PanelRow(
                id="main", title=f"{sym} {params.bar_interval}",
                analysis=chart(interval, cutoff - timedelta(weeks=params.lookback_weeks), cutoff),
                reveal=chart(interval, cutoff - timedelta(weeks=2), period.reveal.end, reveal=True),
                default_height=380,
                analysis_prompt="Trend, structure, key levels? What do you expect next week?",
                reveal_prompt="What happened? What did you miss or get right?",
            ),
        ]
        execution = [
            PanelRow(
                id="h1", title=f"{sym} 1H",
                analysis=chart(Interval.H1, cutoff - timedelta(weeks=2), cutoff),
                reveal=chart(Interval.H1, cutoff - timedelta(days=3), period.reveal.end, reveal=True),
                default_height=340,
                analysis_prompt="Where would you look for an entry?",
                reveal_prompt="Would the entry have worked?",
            ),
            PanelRow(
                id="m15", title=f"{sym} 15M",
                analysis=chart(Interval.M15, cutoff - timedelta(days=3), cutoff),
                default_height=300,
                analysis_prompt="How did the week close?",
            ),
        ]
        return PeriodPages(
            analysis=[AnalysisPage(id="context", title="Higher timeframes", rows=context),
                      AnalysisPage(id="execution", title="Execution", rows=execution)],
            summary=SummaryPage(
                grid=SummaryGrid(columns=2, cell_height=260),
                rows=[PanelRow(
                    id="stats", title="Week stats",
                    analysis=PanelSpec(type="table", state={"source": "weekly_stats"}),
                    reveal=PanelSpec(type="table", state={"source": "weekly_stats", "args": {"week": "reveal"}}),
                    default_height=250,
                    analysis_prompt="Anything in the numbers that changes your read?",
                    reveal_prompt="How did the following week compare?",
                )]),
        )

    def compute(self, source: str, params: WeeklyRandomParams, period: Period, view: DataView,
                args: dict) -> TableData:
        if source != "weekly_stats":
            return super().compute(source, params, period, view, args)
        return weekly_stats(params, period, view, reveal=args.get("week") == "reveal")

    def summary(self, params: WeeklyRandomParams) -> str:
        seed = f" · seed {params.data_seed}" if params.data_seed is not None else ""
        return f"{params.symbol} {params.bar_interval}{seed}"


def weekly_stats(params: WeeklyRandomParams, period: Period, view: DataView, reveal: bool = False) -> TableData:
    """Key numbers for the week (the analysis week, or the reveal week), from data `view` may see."""
    sym, seed = params.symbol, params.data_seed
    window = period.reveal if reveal else period.analysis
    end = min(window.end, view.limit)
    daily = view.bars(sym, Interval.D1, end - timedelta(days=90), end, seed=seed)
    week = view.bars(sym, Interval.H1, window.start, end, seed=seed)
    if daily.height < 21 or week.height == 0:
        return TableData(columns=[TableColumn(name="m", label="Measure")], rows=[["Not enough data"]])
    close = daily["close"].to_list()
    high, low = daily["high"].to_list(), daily["low"].to_list()
    last = close[-1]
    pip = 0.0001 if last < 20 else 0.01
    tr = [max(h - lo, abs(h - pc), abs(lo - pc)) for h, lo, pc in zip(high[1:], low[1:], close[:-1])]
    atr = sum(tr[-14:]) / 14
    sma20 = sum(close[-20:]) / 20
    w_open, w_close = week["open"][0], week["close"][-1]
    w_high, w_low = week["high"].max(), week["low"].min()
    position = (w_close - w_low) / (w_high - w_low) if w_high > w_low else 0.5
    def signed(v: float) -> dict:          # a cell with its own format: +/− and up/down colour
        return {"value": round(v, 1), "format": "signed:1"}

    rows = [
        ["Last close", w_close, None],
        ["Week change", w_close - w_open, signed((w_close - w_open) / pip)],
        ["Week high", w_high, signed((w_high - w_close) / pip)],
        ["Week low", w_low, signed((w_low - w_close) / pip)],
        ["Week range", w_high - w_low, round((w_high - w_low) / pip, 1)],
        ["Close within range", position, None],
        ["Daily ATR(14)", atr, round(atr / pip, 1)],
        ["20-day average", sma20, signed((w_close - sma20) / pip)],
    ]
    return TableData(
        columns=[TableColumn(name="measure", label="Measure"),
                 TableColumn(name="value", label="Value", format="number:5"),
                 TableColumn(name="pips", label="Pips", format="number:1")],
        rows=[[m, round(v, 6), p] for m, v, p in rows],
        caption=("Following week" if reveal else "This week") + " · pips relative to the week's close"
                + "; 'Close within range' is 0 at the low, 1 at the high",
    )
