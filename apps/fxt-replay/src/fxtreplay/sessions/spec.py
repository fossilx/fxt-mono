"""What the user decides when creating a session."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator

from fxtcharts import ChartSpec, StartLayout

from ..names import SLUG
from ..sources import SourceConfig
from ..trading import AccountSpec


class ChartChoice(BaseModel):
    symbol: str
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
    source: SourceConfig                        # a copy, to notice when the original changes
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
        return self

    def start_layout(self) -> StartLayout:
        return StartLayout(self.rows, self.cols, tuple(ChartSpec(c.symbol, c.timeframe) for c in self.charts))
