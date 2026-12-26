"""The built-in synthetic source type (spec 30/31): deterministic generated bars, no setup."""

from __future__ import annotations

from pydantic import BaseModel

from ..core.data import Interval
from ..core.synthetic import SyntheticSource
from .api import SourceInstance, SourceType


class SyntheticNative:
    native = frozenset(Interval)

    def __init__(self, source: SyntheticSource | None = None):
        self._source = source or SyntheticSource()

    def bars(self, symbol, interval, start, end, seed=None):
        if interval in (Interval.M1, Interval.M5):          # generated at 15M; finer isn't available
            from .api import SourceError
            raise SourceError("synthetic data has no bars finer than 15M")
        return self._source.bars(symbol, interval, start, end, seed=seed)

    def inventory(self):
        return None

    def check(self) -> list[str]:
        return []

    def close(self) -> None:
        pass


class SyntheticType(SourceType):
    id = "synthetic"
    name = "Synthetic"
    description = "Generated forex-like bars for any symbol and date. Deterministic, offline, no setup."
    cacheable = False

    class Params(BaseModel):
        pass

    def open(self, params, secrets):
        return SyntheticNative()

    def summary(self, params) -> str:
        return "Generated data for any symbol"


SYNTHETIC_INSTANCE = SourceInstance(slug="synthetic", name="Synthetic data", type="synthetic", origin="builtin")
