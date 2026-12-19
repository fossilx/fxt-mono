"""Currency Strength (spec 21): read the 8 major currencies' strength indices for a week, call each
one strong, neutral or weak, then see what they did the following week.

Data: the `fxew8` equal-weighted currency indices in the lake's custom layer, named `fxew8:EUR` etc.
Synthetic data understands the same names (index-like series near 100).
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..core.data import DataView, Interval
from ..core.model import Period, TimeRange
from ..core.pages import AnalysisPage, GridCell, PeriodPages, SummaryGrid, SummaryPage
from ..core.panels import TableColumn, TableData, TimeMarker, chart_spec_state
from ..core.periods import forex_weeks, week_id, week_monday
from ..core.strategy import CallOption, PageContext, PanelRow, PanelSpec, RowCall, Strategy

CURRENCIES = ("EUR", "USD", "JPY", "GBP", "CHF", "AUD", "CAD", "NZD")
Currency = Literal["EUR", "USD", "JPY", "GBP", "CHF", "AUD", "CAD", "NZD"]

CALL = [CallOption(value="weak", label="Weak", tone="negative"),
        CallOption(value="neutral", label="Neutral", tone="neutral"),
        CallOption(value="strong", label="Strong", tone="positive")]
CALL_LABELS = {o.value: o.label for o in CALL}

TIMEFRAMES = {"15M": Interval.M15, "1H": Interval.H1, "4H": Interval.H4, "1D": Interval.D1}


class CurrencyStrengthParams(BaseModel):
    currencies: list[Currency] = Field(
        default_factory=lambda: list(CURRENCIES), min_length=1, title="Currencies",
        description="The currencies to read each week; each gets a profile on the first page.")
    series: str = Field("fxew8", pattern=r"^[a-z0-9][a-z0-9_.-]*$", title="Index series",
                        description="The lake's custom series holding one index per currency.")
    first_week: date = Field(date(2024, 1, 8), title="First week")
    last_week: date = Field(date(2024, 12, 16), title="Last week")
    data_seed: int | None = Field(
        None, ge=0, le=2**31 - 1, title="Data seed",
        description="Synthetic data only (real sources ignore it). Blank picks one at random.")

    @field_validator("currencies")
    @classmethod
    def _order(cls, v: list[str]) -> list[str]:
        return [c for c in CURRENCIES if c in v]          # canonical order, no duplicates

    @model_validator(mode="after")
    def _range(self) -> CurrencyStrengthParams:
        if self.last_week < self.first_week:
            raise ValueError("last week must not be before first week")
        return self


def _history(label: str, default: int, hi: int):
    return Field(default, ge=1, le=hi, title=label,
                 description=f"How many weeks of {label} bars a chart shows before the cutoff.",
                 json_schema_extra={"unit": "weeks", "group": "History"})


class CurrencyStrengthSettings(BaseModel):
    """Which timeframe the charts open at and how much history each timeframe shows. Change them for
    one session under This session; the session's change log records it."""

    opening_timeframe: Literal["15M", "1H", "4H", "1D"] = Field(
        "1H", title="Opening timeframe", description="The timeframe a chart shows until you switch it.")
    history_15m: int = _history("15M", 1, 8)
    history_1h: int = _history("1H", 4, 26)
    history_4h: int = _history("4H", 12, 104)
    history_1d: int = _history("1D", 52, 260)


class CurrencyStrength(Strategy):
    id = "currency_strength"
    panel_types = ("chart", "table")
    version = 1
    name = "Currency Strength"
    description = "Read the strength of the major currencies each week, call them strong, neutral or weak, " \
                  "then see what they did next."
    Params = CurrencyStrengthParams
    Settings = CurrencyStrengthSettings

    def prepare_params(self, params: CurrencyStrengthParams) -> CurrencyStrengthParams:
        if params.data_seed is None:
            return params.model_copy(update={"data_seed": random.SystemRandom().randrange(1, 1_000_000)})
        return params

    def periods(self, params: CurrencyStrengthParams) -> list[Period]:
        weeks = forex_weeks(params.first_week, params.last_week + timedelta(days=7))
        return [Period(id=week_id(w), label=f"Week of {week_monday(w):%d %b %Y}", analysis=w,
                       reveal=TimeRange(start=w.end, end=nxt.end))
                for w, nxt in zip(weeks, weeks[1:])]

    def pages(self, params: CurrencyStrengthParams, period: Period, ctx: PageContext | None = None) -> PeriodPages:
        st: CurrencyStrengthSettings = (ctx.settings if ctx and isinstance(ctx.settings, CurrencyStrengthSettings)
                                        else CurrencyStrengthSettings())
        cutoff = period.cutoff
        weeks = {Interval.M15: st.history_15m, Interval.H1: st.history_1h,
                 Interval.H4: st.history_4h, Interval.D1: st.history_1d}
        opening = TIMEFRAMES[st.opening_timeframe]

        def chart(symbol: str | None, reveal: bool) -> PanelSpec:
            end = period.reveal.end if reveal else cutoff
            choices = {iv: TimeRange(start=cutoff - timedelta(weeks=w), end=end) for iv, w in weeks.items()}
            extra = {"markers": [TimeMarker(time=cutoff, label="cutoff")], "shade": [period.reveal]} if reveal else {}
            series = [f"{params.series}:{c}" for c in params.currencies] if symbol is None else None
            sym = symbol or series[0]
            return PanelSpec(type="chart", state=chart_spec_state(
                sym, opening, choices[opening].start, end, data_seed=params.data_seed,
                choices=choices, series=series, **extra))

        rows = [PanelRow(
            id="strength", title="Currency strength",
            analysis=chart(None, False), reveal=chart(None, True), default_height=380,
            analysis_prompt="Which currencies are rising, which are falling, and how clearly?",
            reveal_prompt="Who actually led and lagged the following week?",
        )]
        for c in params.currencies:
            rows.append(PanelRow(
                id=f"ccy-{c.lower()}", title=c,
                analysis=chart(f"{params.series}:{c}", False), reveal=chart(f"{params.series}:{c}", True),
                default_height=300,
                call=RowCall(key=c.lower(), options=CALL, title=f"Your call on {c} for the coming week"),
                analysis_prompt=f"What is {c} doing? Is there a clear pattern?",
                reveal_prompt=f"What did {c} do? Did your call hold?",
            ))
        n = len(params.currencies)
        columns = 4 if n >= 4 else n
        cells = [GridCell(row="strength", col_span=columns)] + [GridCell(row=f"ccy-{c.lower()}") for c in params.currencies]
        return PeriodPages(
            analysis=[AnalysisPage(id="strength-page", title="Currency strength", rows=rows)],
            summary=SummaryPage(
                grid=SummaryGrid(columns=columns, min_cell_width=260, cell_height=240, cells=cells),
                rows=[PanelRow(
                    id="calls", title="Your calls",
                    analysis=PanelSpec(type="table", state={"source": "calls"}),
                    reveal=PanelSpec(type="table", state={"source": "calls", "args": {"week": "reveal"}}),
                    default_height=300,
                    analysis_prompt="Do the calls fit together (strong against weak)?",
                    reveal_prompt="Which calls held, and why did the others miss?",
                )]),
        )

    def compute(self, source: str, params: CurrencyStrengthParams, period: Period, view: DataView,
                args: dict, ctx: PageContext | None = None) -> TableData:
        if source != "calls":
            return super().compute(source, params, period, view, args)
        return calls_table(params, period, view, (ctx.inputs if ctx else {}), reveal=args.get("week") == "reveal")

    def summary(self, params: CurrencyStrengthParams) -> str:
        n = len(params.currencies)
        ccy = "all 8 currencies" if n == 8 else ", ".join(params.currencies)
        return f"{ccy} · {params.series}"


def week_change(symbol: str, window: TimeRange, view: DataView, seed: int | None) -> float | None:
    """% change of a series over a window, from 1H bars `view` may see."""
    end = min(window.end, view.limit)
    if end <= window.start:
        return None
    bars = view.bars(symbol, Interval.H1, window.start, end, seed=seed)
    if bars.height == 0:
        return None
    first, last = bars["open"][0], bars["close"][-1]
    return (last / first - 1.0) * 100.0 if first else None


def calls_table(params: CurrencyStrengthParams, period: Period, view: DataView, inputs: dict[str, str],
                reveal: bool = False) -> TableData:
    window = period.reveal if reveal else period.analysis
    changes = {c: week_change(f"{params.series}:{c}", window, view, params.data_seed) for c in params.currencies}
    ranked = sorted((c for c in params.currencies if changes[c] is not None), key=lambda c: -changes[c])
    rank = {c: i + 1 for i, c in enumerate(ranked)}
    rows = []
    for c in params.currencies:
        call = inputs.get(c.lower())
        ch = changes[c]
        cells = [c, CALL_LABELS.get(call, "—"),
                 None if ch is None else {"value": round(ch, 2), "format": "signed:2"}, rank.get(c)]
        if reveal:
            if call is None or ch is None or call == "neutral":
                fits = "—"
            else:
                fits = "yes" if (call == "strong") == (ch > 0) else "no"
            cells.append(fits)
        rows.append(cells)
    columns = [TableColumn(name="ccy", label="Currency"), TableColumn(name="call", label="Your call"),
               TableColumn(name="change", label="Change %", format="signed:2"),
               TableColumn(name="rank", label="Rank", format="number:0")]
    if reveal:
        columns.append(TableColumn(name="fits", label="Call held"))
    return TableData(columns=columns, rows=rows,
                     caption=("Following week" if reveal else "This week, up to the cutoff")
                     + " · change of each index over the week · rank 1 = strongest")
