"""Indicators calculated in Python and drawn by the chart page.

To add one, subclass `Indicator` with the `@register` decorator (see library.py). The chart's
Indicators menu, settings dialog and saved layouts pick it up from the class.
"""

from .base import SOURCES, Fill, Indicator, Level, Plot, catalog, get, register, run
from . import library  # noqa: F401  (registers the bundled indicators)

__all__ = ["SOURCES", "Fill", "Indicator", "Level", "Plot", "catalog", "get", "register", "run"]
