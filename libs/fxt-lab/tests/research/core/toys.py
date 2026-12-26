"""Toy components and an in-memory data source for the core tests.

A three-stage chain shaped like the real one: bars → toy sampler → toy labeler → toy weighting.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

import polars as pl
from pydantic import Field

from fxtlab.research.core import (
    Bars,
    BuildContext,
    Column,
    ComponentConfig,
    FileRef,
    SymbolKey,
    InputDecl,
    Kind,
    Loaded,
    TableContract,
    Upstream,
    component,
)

DS = SymbolKey(source="test", market="forex", symbol="EURJPY")

# --- contracts and kind bases -----------------------------------------------------------------

EVENTS = TableContract(
    name="events",
    columns=(
        Column("event_id", pl.String),
        Column("symbol", pl.String),
        Column("t0", pl.Datetime),
        Column("direction", pl.Int8),
        Column("price_t0", pl.Float64),
    ),
    builder_columns=("event_id", "symbol"),
    key=("t0",),
    sort=("t0",),
    time_column="t0",
    checks=(("direction_pm1", lambda df: df["direction"].is_in([1, -1]).all()),),
)

LABELS = TableContract(
    name="labels",
    columns=(
        Column("event_id", pl.String),
        Column("symbol", pl.String),
        Column("t0", pl.Datetime),
        Column("t1", pl.Datetime, nullable=True),
        Column("ret", pl.Float64, nullable=True),
    ),
    builder_columns=("symbol",),
    key=("event_id",),
    sort=("t0",),
    time_column="t0",
)

WEIGHTS = TableContract(
    name="weights",
    columns=(Column("event_id", pl.String), Column("symbol", pl.String), Column("weight", pl.Float64)),
    builder_columns=("symbol",),
    key=("event_id",),
    time_column=None,
    partition_by_year=False,
)


class ToySamplerBase(ComponentConfig):
    contract = EVENTS

    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        ids = [hashlib.sha256(f"{ctx.config_hash}|{ctx.symbol}|{t.isoformat()}".encode()).hexdigest()[:16]
               for t in df["t0"]]
        return df.with_columns(pl.Series("event_id", ids, dtype=pl.String),
                               pl.lit(ctx.symbol).alias("symbol"))

    def partition_years(self, inputs) -> set[int]:
        return set(inputs.bars("1HOUR")["time"].dt.year().unique().to_list())


class _AddSymbol(ComponentConfig):
    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        return df.with_columns(pl.lit(ctx.symbol).alias("symbol"))


class ToyLabelerBase(_AddSymbol):
    contract = LABELS


class ToyWeightingBase(_AddSymbol):
    contract = WEIGHTS


# --- components -----------------------------------------------------------------------------

CALLS: dict[str, int] = {"sampler": 0, "labeler": 0, "weighting": 0}


@component(kind="sampler", name="toy_jump", version=1)
class ToyJump(ToySamplerBase):
    """Fires when a bar's close moves more than h from the previous close."""

    h: float = Field(1.0, gt=0, description="jump size")
    note: str = Field("", exclude=True)

    def requires(self) -> tuple[InputDecl, ...]:
        return (Bars("1HOUR", ("time", "close")),)


@ToyJump.implementation
def _jump(inputs, cfg: ToyJump) -> pl.DataFrame:
    CALLS["sampler"] += 1
    bars = inputs.bars("1HOUR")
    d = bars.with_columns(diff=pl.col("close").diff())
    fired = d.filter(pl.col("diff").abs() > cfg.h)
    return fired.select(
        (pl.col("time") + pl.duration(hours=1)).alias("t0"),
        pl.col("diff").sign().cast(pl.Int8).alias("direction"),
        pl.col("close").alias("price_t0"),
        pl.col("diff").alias("jump"),  # an extra column
    )


@component(kind="labeler", name="toy_horizon", version=1)
class ToyHorizon(ToyLabelerBase):
    """Side-adjusted return n bars after the event."""

    n: int = Field(2, ge=1)

    def requires(self) -> tuple[InputDecl, ...]:
        return (Upstream("events", Kind.SAMPLER), Bars("1HOUR", ("time", "close")))


@ToyHorizon.implementation
def _horizon(inputs, cfg: ToyHorizon) -> pl.DataFrame:
    CALLS["labeler"] += 1
    ev = inputs.upstream("events")
    bars = inputs.bars("1HOUR").with_columns(t_close=pl.col("time") + pl.duration(hours=1))
    closes = dict(zip(bars["t_close"], bars["close"], strict=True))
    t1s, rets = [], []
    for t0, p0, d in zip(ev["t0"], ev["price_t0"], ev["direction"], strict=True):
        t1 = t0 + timedelta(hours=cfg.n)
        if t1 in closes:
            t1s.append(t1)
            rets.append(float(d) * (closes[t1] - p0))
        else:
            t1s.append(None)
            rets.append(None)
    return pl.DataFrame({"event_id": ev["event_id"], "t0": ev["t0"],
                         "t1": pl.Series(t1s, dtype=pl.Datetime("us")),
                         "ret": pl.Series(rets, dtype=pl.Float64)})


@component(kind="weighting", name="toy_flat", version=1)
class ToyFlat(ToyWeightingBase):
    """Weight 1 for every resolved label."""

    def requires(self) -> tuple[InputDecl, ...]:
        return (Upstream("labels", Kind.LABELER),)


@ToyFlat.implementation
def _flat(inputs, cfg: ToyFlat) -> pl.DataFrame:
    CALLS["weighting"] += 1
    lab = inputs.upstream("labels").filter(pl.col("ret").is_not_null())
    return lab.select("event_id", pl.lit(1.0).alias("weight"))


# --- in-memory data source --------------------------------------------------------------------


def make_bars(start: datetime, hours: int, seed: int = 0) -> pl.DataFrame:
    """Hourly bars with deterministic jumps (open times)."""
    times, closes, price = [], [], 100.0
    for i in range(hours):
        step = ((i * 7919 + seed * 104729) % 11 - 5) * 0.3  # in [-1.5, 1.5]
        price += step
        times.append(start + timedelta(hours=i))
        closes.append(round(price, 6))
    return pl.DataFrame({"time": pl.Series(times, dtype=pl.Datetime("us")), "close": closes})


class MemorySource:
    """A lake stand-in: bars per (symbol, interval), one FileRef per year."""

    def __init__(self) -> None:
        self.bars: dict[tuple[str, str], pl.DataFrame] = {}
        self.loads = 0
        self.format_version = 1

    def data_id(self, decl: InputDecl) -> str:
        assert isinstance(decl, Bars)
        return f"bars/{decl.interval}@TestBars{self.format_version}"

    def _year_sha(self, df: pl.DataFrame) -> str:
        return hashlib.sha256(df.write_csv().encode()).hexdigest()

    def _refs(self, symbol: str, interval: str) -> list[FileRef]:
        df = self.bars[(symbol, interval)]
        out = []
        for y in sorted(df["time"].dt.year().unique().to_list()):
            part = df.filter(pl.col("time").dt.year() == y)
            out.append(FileRef(root="lake", path=f"bars/{symbol}/{interval}/{y}.parquet",
                               sha256=self._year_sha(part), typeid="TestBars@1"))
        return out

    def load(self, decl: InputDecl, ds: SymbolKey) -> Loaded:
        assert isinstance(decl, Bars)
        self.loads += 1
        symbol = decl.symbol or ds.symbol
        df = self.bars[(symbol, decl.interval)]
        return Loaded(df.select(decl.columns), tuple(self._refs(symbol, decl.interval)))

    def sha256(self, ref: FileRef) -> str | None:
        for (symbol, interval) in self.bars:
            for r in self._refs(symbol, interval):
                if r.path == ref.path:
                    return r.sha256
        return None
