"""The indicator contract, and what the chart page needs to know about each one. No Qt."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, ClassVar, Literal

import numpy as np
from fxtshell.settings.schema import clean_layer, describe
from pydantic import BaseModel

from ..core.bars import Bars

SOURCES = Literal["close", "open", "high", "low", "hl2", "hlc3", "ohlc4"]


@dataclass(frozen=True, slots=True)
class Plot:
    key: str                          # the name in the dict that compute() returns
    title: str
    color: str                        # "#rrggbb", or "$name" to use the color parameter `name`
    kind: Literal["line", "histogram", "columns", "circles", "step", "area"] = "line"
    width: int = 1
    style: Literal["solid", "dashed", "dotted"] = "solid"
    down_color: str = ""              # columns/histogram: color while the value is below zero


@dataclass(frozen=True, slots=True)
class Fill:
    top: str                          # plot keys
    bottom: str
    color: str
    opacity: float = 0.1


@dataclass(frozen=True, slots=True)
class Level:
    price: float
    title: str = ""
    color: str = "#8b94a3"


class Indicator:
    """One kind of indicator. Charts can hold any number of copies, each with its own parameters."""

    id: ClassVar[str]
    title: ClassVar[str]
    short: ClassVar[str]
    overlay: ClassVar[bool] = False   # True: over the candles; False: in its own pane below
    plots: ClassVar[tuple[Plot, ...]]
    fills: ClassVar[tuple[Fill, ...]] = ()
    levels: ClassVar[tuple[Level, ...]] = ()

    class Params(BaseModel):
        """Whole numbers, decimals, booleans, choices, and colors (`json_schema_extra={"color": True}`)."""

    @staticmethod
    def warmup(p: Any) -> int:
        """Extra bars to read before the first one shown, so early values are settled."""
        return 500

    @staticmethod
    def compute(bars: Bars, p: Any) -> dict[str, np.ndarray]:
        """One array per plot key, each as long as `bars`; NaN leaves a gap.

        A value may only use its own bar and earlier ones: the chart keeps old values and asks
        again only for the bars that changed.
        """
        raise NotImplementedError


_REGISTRY: dict[str, type[Indicator]] = {}


def register(cls: type[Indicator]) -> type[Indicator]:
    if cls.id in _REGISTRY:
        raise ValueError(f"indicator id '{cls.id}' is already used")
    keys = {p.key for p in cls.plots}
    missing = {k for f in cls.fills for k in (f.top, f.bottom)} - keys
    colors = [p.color for p in cls.plots] + [f.color for f in cls.fills]
    missing |= {c for c in colors if c.startswith("$") and c[1:] not in cls.Params.model_fields}
    if missing:
        raise ValueError(f"indicator '{cls.id}' refers to unknown names: {', '.join(sorted(missing))}")
    _REGISTRY[cls.id] = cls
    return cls


def get(indicator_id: str) -> type[Indicator]:
    if indicator_id not in _REGISTRY:
        raise ValueError(f"unknown indicator '{indicator_id}'")
    return _REGISTRY[indicator_id]


def _inputs(model: type[BaseModel]) -> list[dict[str, Any]]:
    """The parameters as the chart library's input schema."""
    out = []
    for f in describe(model):
        extra = model.model_fields[f.key].json_schema_extra
        color = isinstance(extra, dict) and extra.get("color")
        row: dict[str, Any] = {"key": f.key, "title": f.title, "defval": f.default,
                               "type": "color" if color else {"choice": "string", "text": "string"}.get(f.kind, f.kind)}
        for ours, theirs in (("minimum", "min"), ("maximum", "max"), ("step", "step")):
            value = getattr(f, ours)
            if value is not None:
                row[theirs] = value
        if f.choices:
            row["options"] = [c["value"] for c in f.choices]
            row["display"] = {"options": {c["value"]: c["label"] for c in f.choices}}
        out.append(row)
    return out


def catalog() -> list[dict[str, Any]]:
    return [{
        "id": c.id, "title": c.title, "short": c.short, "overlay": c.overlay, "inputs": _inputs(c.Params),
        "plots": [asdict(p) for p in c.plots], "fills": [asdict(f) for f in c.fills],
        "levels": [asdict(v) for v in c.levels],
    } for c in _REGISTRY.values()]


def run(indicator_id: str, params: dict[str, Any], bars: Bars) -> dict[str, np.ndarray]:
    """Check the parameters (bad ones fall back to their defaults) and calculate."""
    cls = get(indicator_id)
    kept, _ = clean_layer(cls.Params, params)
    values = cls.compute(bars, cls.Params.model_validate(kept))
    for p in cls.plots:
        if len(values[p.key]) != len(bars):
            raise ValueError(f"indicator '{cls.id}': '{p.key}' has {len(values[p.key])} values for {len(bars)} bars")
    return values


def warmup(indicator_id: str, params: dict[str, Any]) -> int:
    cls = get(indicator_id)
    kept, _ = clean_layer(cls.Params, params)
    return cls.warmup(cls.Params.model_validate(kept))
