"""What the user decides when creating a session."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator

from fxtcharts import ChartSpec, StartLayout

from ..names import SLUG
from ..sources import SourceConfig
from ..trading import AccountSpec


def symbol_id(source_id: str, symbol: str) -> str:
    """How a session names a symbol: "lake:EURUSD"."""
    return f"{source_id}:{symbol}"


class SourceUse(BaseModel):
    """A source in a session, as a copy of its settings, to notice when the original changes."""

    source: SourceConfig
    symbols: list[str] | None = None            # None: all it has


class ChartChoice(BaseModel):
    symbol: str                                 # its id, "lake:EURUSD"
    timeframe: str = "60"


class AccountChoice(BaseModel):
    balance: float = Field(10_000, gt=0)
    currency: str = Field("USD", pattern="^[A-Z]{3}$")
    commission_per_lot: float = Field(0, ge=0)
    leverage: float = Field(50, gt=0)
    fixed_rates: dict[str, float] = {}

    def spec(self) -> AccountSpec:
        return AccountSpec(**self.model_dump())


class SessionSpec(BaseModel):
    name: str = Field(min_length=1)
    slug: str = Field(pattern=f"^{SLUG}$")
    trading: SourceUse                          # sets the clock, and trades fill at its prices
    broker: SourceConfig | None = None          # says what can be traded and how, if the trading source doesn't
    references: list[SourceUse] = []            # only to look at
    start: int                                  # replay-start and replay-end, UTC seconds
    end: int
    history_days: int = Field(730, ge=0)        # shown before replay-start
    rows: int = Field(1, ge=1, le=4)
    cols: int = Field(1, ge=1, le=4)
    charts: list[ChartChoice] = Field(min_length=1)
    account: AccountChoice = AccountChoice()

    @field_validator("name")
    @classmethod
    def _trim(cls, name: str) -> str:
        return name.strip()

    @model_validator(mode="after")
    def _consistent(self) -> SessionSpec:
        if self.end <= self.start:
            raise ValueError("the replay must end after it starts")
        if len(self.charts) > self.rows * self.cols:
            raise ValueError("there are more charts than places in the grid")
        ids = [use.source.id for use in self.uses]
        if len(ids) != len(set(ids)):
            raise ValueError("a source can be in a session only once")
        if wrong := [c.symbol for c in self.charts if c.symbol.partition(":")[0] not in ids]:
            raise ValueError(f"no source of this session has {wrong[0]}")
        return self

    @property
    def uses(self) -> list[SourceUse]:
        return [self.trading, *self.references]

    @property
    def configs(self) -> list[SourceConfig]:
        """Of everything it uses."""
        return [*([self.broker] if self.broker else []), *(use.source for use in self.uses)]

    def start_layout(self) -> StartLayout:
        return StartLayout(self.rows, self.cols, tuple(ChartSpec(c.symbol, c.timeframe) for c in self.charts))
