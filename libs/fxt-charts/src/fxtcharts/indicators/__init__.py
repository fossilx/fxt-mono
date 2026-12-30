"""Indicators calculated in Python and drawn by the chart page.

To add one, subclass `Indicator` with the `@register` decorator (see library.py). The chart's
Indicators menu, settings dialog and saved layouts pick it up from the class.

An app that lets its users add their own gives them to `set_added` instead, after `check`.
"""

from .base import (
    SOURCES, Fill, Indicator, IndicatorError, Level, Plot, catalog, get, register, run, set_added,
)
from .checks import check
from . import library  # noqa: F401  (registers the bundled indicators)

__all__ = ["SOURCES", "Fill", "Indicator", "IndicatorError", "Level", "Plot", "catalog", "check", "get", "register",
           "run", "set_added"]
