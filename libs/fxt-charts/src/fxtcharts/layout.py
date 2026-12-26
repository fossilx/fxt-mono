"""What a chart workspace looks like the first time it opens. No Qt.

Afterwards the workspace saves itself as an opaque string (ChartModel.layoutChanged).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class IndicatorSpec:
    id: str                                                  # a Python indicator, e.g. "bbands"
    params: dict[str, Any] = field(default_factory=dict)     # only what differs from the defaults


@dataclass(frozen=True, slots=True)
class ChartSpec:
    symbol: str
    timeframe: str = "60"
    indicators: tuple[IndicatorSpec, ...] = ()


@dataclass(frozen=True, slots=True)
class StartLayout:
    """A grid of charts, filled row by row. Cells without a chart repeat the first one."""

    rows: int = 1
    cols: int = 1
    charts: tuple[ChartSpec, ...] = ()

    def __post_init__(self) -> None:
        if not (1 <= self.rows <= 4 and 1 <= self.cols <= 4):
            raise ValueError("a chart grid has 1 to 4 rows and columns")
        if len(self.charts) > self.rows * self.cols:
            raise ValueError(f"{len(self.charts)} charts don't fit in {self.rows} x {self.cols}")
