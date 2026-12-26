"""fxt-charts: a TradingView-style chart workspace as a QML component, with Python indicators.

    from fxtcharts import ChartModel, Line, ReplayFeed       # Python
    import FxtCharts                                         # QML: ChartWorkspace { model: ... }

It draws what a feed provides plus the lines and markers an app adds. It knows nothing about
trades, sessions or where the data comes from.
"""

from .core.bars import LABELS, TIMEFRAMES, Bars
from .core.feed import Feed, ReplayFeed
from .core.source import BarSource, Instrument
from .layout import ChartSpec, IndicatorSpec, StartLayout
from .marks import Line, Marker

__version__ = "0.2.0"
__all__ = ["LABELS", "TIMEFRAMES", "BarSource", "Bars", "ChartModel", "ChartSpec", "Feed", "IndicatorSpec",
           "Instrument", "Line", "Marker", "ReplayFeed", "StartLayout", "__version__"]


def __getattr__(name: str):
    # Imported on demand so feeds and indicators stay usable without Qt.
    if name == "ChartModel":
        from .qt.model import ChartModel
        return ChartModel
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
