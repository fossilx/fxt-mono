"""Plugins that ship with the app. They load through the same passes as any other plugin."""

from __future__ import annotations

from pathlib import Path

from ..core.panels import PANEL_TYPES
from .api import Plugin, QtRenderer

_QML = Path(__file__).resolve().parent.parent / "qt" / "qml" / "panels"


class CorePanels(Plugin):
    """The app's own panel types: financial chart and computed table."""
    id = "core-panels"
    name = "Core panels"
    version = "1.0.0"
    description = "Financial chart (Lightweight Charts) and strategy-computed table panels."

    def panel_types(self):
        return [PANEL_TYPES["chart"], PANEL_TYPES["table"]]

    def qt_renderers(self):
        return {"chart": QtRenderer(qml=_QML / "ChartPanel.qml"),
                "table": QtRenderer(qml=_QML / "TablePanel.qml")}


class CoreSources(Plugin):
    """Data source types that ship with the app (spec 31). Synthetic data is built in."""
    id = "core-sources"
    name = "Core data sources"
    version = "1.0.0"
    description = "The fxt data lake (yearly Parquet bars, read with DuckDB)."

    def source_types(self):
        from ..sources.lake import LakeType
        return [LakeType]


class WeeklyRandomPlugin(Plugin):
    id = "weekly-random"
    name = "Weekly Random"
    version = "2.0.0"
    description = "Example strategy on synthetic data: analyze a forex week, reveal the next."
    requires = {"core-panels": ">=1.0"}

    def strategies(self):
        from ..strategies.weekly_random import WeeklyRandom
        return [WeeklyRandom]


class CurrencyStrengthPlugin(Plugin):
    id = "currency-strength"
    name = "Currency Strength"
    version = "1.0.0"
    description = "Read the major currencies' strength indices each week and call them strong, neutral or weak."
    requires = {"core-panels": ">=1.0"}

    def strategies(self):
        from ..strategies.currency_strength import CurrencyStrength
        return [CurrencyStrength]


BUNDLED: list[type[Plugin]] = [CorePanels, CoreSources, WeeklyRandomPlugin, CurrencyStrengthPlugin]
