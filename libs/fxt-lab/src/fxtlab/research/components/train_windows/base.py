#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.train_windows.base`

`WindowRows` is what a window sees for one fold: the usable rows' `t0`, year
and symbol, the test year and the test block's first `t0`. A window returns
a bool per row; the CV scheme keeps rows that are earlier than the test block,
inside the window and not purged.

In a config, a window is written as a name (`"rolling"`, `"rolling@1"`,
`"train_window/rolling@1"`) or a table with a `type` and its parameters
(`{ type = "rolling", years = 2 }`), and stored as
`{"type": "train_window/rolling@1", "years": 2}`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from fxtlab.research.core import ComponentConfig, ComponentError, Kind, components

__all__ = ["TrainWindowConfig", "WindowRows", "train_window", "train_window_names"]


@dataclass(frozen=True)
class WindowRows:
    t0: np.ndarray              # datetime64, one per usable row
    year: np.ndarray            # calendar year of t0
    symbol: np.ndarray
    test_year: int
    test_start: np.datetime64   # first t0 of the test block


class TrainWindowConfig(ComponentConfig):
    """ Unregistered base for training windows. """

    def mask(self, rows: WindowRows) -> np.ndarray:
        out = np.asarray(self.call(rows), dtype=bool)
        if out.shape != rows.year.shape:
            raise ComponentError(f"{self.typeid()} returned {out.shape} for {rows.year.shape} rows")
        return out

    def stored(self) -> dict[str, Any]:
        """ The form a CV config stores: type id + parameters. """
        return {"type": self.typeid(), **self.payload()}


def train_window(value: TrainWindowConfig | str | Mapping[str, Any]) -> TrainWindowConfig:
    """ A window config from a config, a name or `{"type": name, **params}`. Raises ValueError
        (not TypeError) so pydantic reports it as a validation error of the CV config. """
    if isinstance(value, TrainWindowConfig):
        return value
    if isinstance(value, str):
        ref, params = value, {}
    elif isinstance(value, Mapping):
        params = dict(value)
        ref = params.pop("type", None)
        if not isinstance(ref, str):
            raise ValueError(f"a training window needs a 'type', got {dict(value)!r}")  # noqa: TRY004
    else:
        raise ValueError(f"not a training window: {value!r}")  # noqa: TRY004
    ref = ref.removeprefix(f"{Kind.TRAIN_WINDOW.value}/")
    if "/" in ref:
        raise ValueError(f"{value!r} isn't a training window")
    name, _, version = ref.partition("@")
    if name not in train_window_names():
        raise ValueError(f"unknown training window {name!r}; known: {', '.join(train_window_names())}")
    cls = components.get(Kind.TRAIN_WINDOW, name, int(version) if version else None)
    return cls.model_validate(params)


def train_window_names() -> tuple[str, ...]:
    return tuple(sorted({c.name for c in components.list(Kind.TRAIN_WINDOW)}))
