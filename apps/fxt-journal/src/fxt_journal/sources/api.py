"""Data source types and instances (spec 31). No Qt.

A *source type* (from a plugin) knows how to read one kind of store; its `Params` model becomes a
generated form. A *source instance* is a named configuration of a type that the user creates in
settings (several per type are fine: two lakes, two logins). Secret params (field hint
`secret: True`) are never kept in the instance; they come from the secret store.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar, Literal, Protocol

import polars as pl
from pydantic import BaseModel, Field

from ..core.address import SLUG_PATTERN
from ..core.data import Interval

# {symbol: {interval: [years]}}; None from `inventory()` means "anything" (synthetic, most APIs)
Inventory = dict[str, dict[Interval, list[int]]]


class SourceError(OSError):
    """A source can't be opened or can't deliver data (missing folder, login failed, no such symbol)."""


class SourceInstance(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN.pattern)
    name: str
    type: str
    params: dict[str, Any] = {}            # non-secret params only
    origin: Literal["user", "builtin", "preset"] = "user"


class NativeSource(Protocol):
    """What a source type's `open()` returns. The app adds resampling, caching and visibility."""

    native: frozenset[Interval]            # intervals the store can return as they are

    def bars(self, symbol: str, interval: Interval, start: datetime, end: datetime,
             seed: int | None = None) -> pl.DataFrame:
        """Bars of a native interval whose open time is in UTC [start, end), sorted, BAR_SCHEMA columns.
        `end` may be null (the app fills time + interval). Empty frame when there is nothing."""

    def inventory(self) -> Inventory | None: ...

    def check(self) -> list[str]:
        """Problems for the Test button ([] = fine)."""

    def close(self) -> None: ...


class SourceType:
    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str] = ""
    Params: ClassVar[type[BaseModel]]
    cacheable: ClassVar[bool] = True       # False: the source is cheap/deterministic, skip the bar cache

    def open(self, params: BaseModel, secrets: dict[str, str]) -> NativeSource:
        raise NotImplementedError

    def presets(self) -> list[SourceInstance]:
        """Ready-made instances (read-only in the UI; slug `<something>.<name>` is fine)."""
        return []

    def summary(self, params: BaseModel) -> str:
        """One line describing an instance (shown under its name)."""
        return ""

    @classmethod
    def secret_fields(cls) -> list[str]:
        out = []
        for key, f in cls.Params.model_fields.items():
            extra = f.json_schema_extra if isinstance(f.json_schema_extra, dict) else {}
            if extra.get("secret"):
                out.append(key)
        return out


SOURCE_TYPES: dict[str, type[SourceType]] = {}     # filled by plugins (pass 2)
