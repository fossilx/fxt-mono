"""Panel type definitions (front-end neutral). Renderers live in the front ends."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .data import Interval
from .model import TimeRange


class TimeMarker(BaseModel):
    time: datetime
    label: str = ""
    kind: Literal["cutoff", "note"] = "cutoff"


class Viewport(BaseModel):
    from_time: float | None = None      # UTC seconds of the left edge
    to_time: float | None = None        # UTC seconds of the right edge


DrawingKind = Literal["hline", "vline", "trendline", "ray", "extline", "channel", "fib", "rect", "text", "marker"]

# How many (time, price) points each kind has. hline uses only the price, vline only the time;
# a channel is its base line (two points) plus a third point that sets the parallel line.
DRAWING_POINTS: dict[str, int] = {
    "hline": 1, "vline": 1, "text": 1, "marker": 1,
    "trendline": 2, "ray": 2, "extline": 2, "rect": 2, "fib": 2,
    "channel": 3,
}


# Colours are palette names, resolved by the theme's chart tokens (drawingBlue, drawingRed, ...),
# so drawings follow the theme like everything else.
DrawingColor = Literal["blue", "green", "red", "yellow", "purple", "gray"]


class DrawingStyle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    color: DrawingColor | None = None             # None = the theme's default drawing colour
    width: Literal[1, 2, 3] | None = None         # None = normal (1.5 px)
    dash: Literal["solid", "dashed", "dotted"] | None = None


class Drawing(BaseModel):
    """A chart drawing in time/price coordinates (never pixels), in our own format (spec 11)."""

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    kind: DrawingKind
    points: list[tuple[datetime, float]]
    style: DrawingStyle = DrawingStyle()
    text: str | None = Field(default=None, max_length=500)
    # Markers (spec 07): a link name (unique per chart and period) and an icon "<set>:<name>".
    name: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    icon: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]*:[a-z0-9][a-z0-9_.-]*$", max_length=120)
    tf: Interval | None = None          # the timeframe showing when it was drawn (spec 21); shown on hover

    @model_validator(mode="after")
    def _check_points(self) -> "Drawing":
        want = DRAWING_POINTS[self.kind]
        if len(self.points) != want:
            raise ValueError(f"a {self.kind} drawing needs {want} point(s), got {len(self.points)}")
        if self.kind == "marker" and not self.name:
            raise ValueError("a marker needs a name")
        return self


MAX_DRAWINGS = 500


class ChartSettings(BaseModel):
    """Per (row id, side), session-wide, carried forward."""

    style: Literal["candles", "bars", "line", "area"] = "candles"
    magnet: bool = False            # snap drawing points to the nearest open/high/low/close
    show_carried: bool = True       # reveal side: show the analysis drawings
    # Earlier drawings (spec 11): show this many previous periods' drawings of the same row,
    # read-only and never saved here. A period can override the number (ChartState.import_periods).
    import_periods: int = Field(1, ge=0, le=20)
    import_reveal: bool = False     # also the drawings made on those periods' reveal charts
    # Charts with several series (spec 21): where each line's 0% is. "week": the period's analysis
    # start; "view": the left edge of the visible range; "raw": the series' own values.
    baseline: Literal["week", "view", "raw"] = "week"


class ChartState(BaseModel):
    """Per (period id, row id, side)."""

    symbol: str
    interval: Interval
    range: TimeRange
    viewport: Viewport | None = None
    markers: list[TimeMarker] = []
    shade: list[TimeRange] = []
    drawings: list[Drawing] = Field(default=[], max_length=MAX_DRAWINGS)   # this period only
    data_seed: int | None = None              # synthetic data only: which generated history
    import_periods: int | None = Field(None, ge=0, le=20)   # this period's override of the row default
    # Timeframe switching (spec 21): the intervals this chart may show, each with its data range.
    # Empty = fixed `interval`/`range`. `interval` is the one showing; each keeps its own zoom.
    choices: dict[Interval, TimeRange] = {}
    viewports: dict[Interval, Viewport] = {}
    # Several series (spec 21): one line per symbol instead of candles for `symbol`.
    series: list[str] = Field(default=[], max_length=16)

    def effective_range(self) -> TimeRange:
        return self.choices.get(self.interval, self.range)

    @model_validator(mode="after")
    def _unique_names(self) -> "ChartState":
        if self.choices and self.interval not in self.choices:
            raise ValueError(f"interval {self.interval.value} is not one of the chart's choices")
        names = [d.name for d in self.drawings if d.name]
        dup = {n for n in names if names.count(n) > 1}
        if dup:
            raise ValueError(f"two drawings named '{sorted(dup)[0]}' on one chart")
        return self


class TableColumn(BaseModel):
    name: str
    label: str
    # "text", "number:<decimals>", "signed:<decimals>" (shows + and colours up/down),
    # "percent:<decimals>" (value 0.0123 → 1.23 %), "time" (UTC seconds or ISO)
    format: str = "text"
    align: Literal["left", "right", "center"] | None = None     # None: right for numbers


class TableData(BaseModel):
    """What a strategy computation returns for a `table` panel.

    A cell is a plain value, or {"value": v, "format": "..."} to override the column's format.
    """
    columns: list[TableColumn]
    rows: list[list[Any]]
    caption: str | None = None


class TableState(BaseModel):
    """Per (period id, row id, side). The table is computed, so the state only says what to compute."""
    source: str                               # the strategy computation's name
    args: dict[str, Any] = {}


class TableSettings(BaseModel):
    pass


DEFAULT_ROW_HEIGHT = 360        # app-wide fallback when neither the strategy nor the panel type sets one
MIN_ROW_HEIGHT = 120
MAX_ROW_HEIGHT = 2000


class PanelType(BaseModel):
    type_id: str
    default_height: int | None = None
    x_kind: Literal["time", "number", "category"]
    fidelity: Literal["full", "partial", "none"]
    State: ClassVar[type[BaseModel]]
    Settings: ClassVar[type[BaseModel]]


class ChartPanelType(PanelType):
    State: ClassVar[type[BaseModel]] = ChartState
    Settings: ClassVar[type[BaseModel]] = ChartSettings


class TablePanelType(PanelType):
    State: ClassVar[type[BaseModel]] = TableState
    Settings: ClassVar[type[BaseModel]] = TableSettings


PANEL_TYPES: dict[str, PanelType] = {
    "chart": ChartPanelType(type_id="chart", x_kind="time", fidelity="full", default_height=360),
    "table": TablePanelType(type_id="table", x_kind="category", fidelity="full", default_height=220),
}


def row_default_height(row_default: int | None, panel_type: str) -> int:
    """Resolution order: the strategy's row value, then the panel type's, then the app-wide default."""
    if row_default:
        return row_default
    ptype = PANEL_TYPES.get(panel_type)
    return (ptype.default_height if ptype and ptype.default_height else None) or DEFAULT_ROW_HEIGHT


def chart_spec_state(symbol: str, interval: Interval, start: datetime, end: datetime,
                     markers: list[TimeMarker] | None = None,
                     shade: list[TimeRange] | None = None,
                     data_seed: int | None = None,
                     choices: dict[Interval, TimeRange] | None = None,
                     series: list[str] | None = None) -> dict[str, Any]:
    """Helper for strategies: initial chart state as JSON-able dict. With `choices`, the chart can
    switch timeframes; `interval` must be one of them and `start`/`end` should match its range."""
    return ChartState(
        symbol=symbol, interval=interval, range=TimeRange(start=start, end=end),
        markers=markers or [], shade=shade or [], data_seed=data_seed,
        choices=choices or {}, series=series or [],
    ).model_dump(mode="json")


# State keys a strategy decides; what a front end saved never overrides them (spec 21).
STRATEGY_OWNED_CHART_KEYS = ("symbol", "range", "choices", "series", "markers", "shade", "data_seed")
