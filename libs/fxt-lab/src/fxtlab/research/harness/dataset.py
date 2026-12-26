#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.harness.dataset`

One frame with everything an evaluation needs, one row per label:

    labels    event_id, symbol, strategy_id, t0, t1, side, ret, target, status
    weights   life_start, life_end, uniqueness, weight, weight_uniq
    quotes    mid_t0, entry_cost, exit_cost      (half spreads as log-return fractions)
    features  one column per feature name, as of t0 (backward as-of join)

Built from previews (notebooks) or from stored artifacts:

    ds = make_dataset(lab, w, features=[f], quotes=hourly_bars)          # Previews
    ds = load_dataset(research, source, EURJPY, labels=K2, weights=K3, features=[K4])

Quotes: entry at t0 uses the event bar's closing bid/ask; exit at t1 uses the
closing quote of the bar ending at t1 when t1 is a bar close (timeouts), else
half the mean spread of the bar containing t1 (barrier exits inside a bar).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta

import polars as pl

from fxtlake.derived.bars import INTERVALS
from fxtlab.research.components.features import FeatureGroupConfig, features_at, to_wide
from fxtlab.research.core import (
    Bars,
    ComponentConfig,
    DataSource,
    Kind,
    Preview,
    Research,
    SymbolKey,
    components,
    read_artifact,
    read_metas,
)

__all__ = ["QUOTE_COLUMNS", "Dataset", "concat_datasets", "load_dataset", "make_dataset", "quote_costs"]

QUOTE_COLUMNS = ("time", "mid_close", "bid_close", "ask_close", "spread_mean")
LABEL_COLUMNS = ("event_id", "symbol", "strategy_id", "t0", "t1", "side", "ret", "target", "status")
WEIGHT_COLUMNS = ("life_start", "life_end", "uniqueness", "weight", "weight_uniq")


@dataclass(frozen=True)
class Dataset:
    frame: pl.DataFrame                       # every label, any status
    features: tuple[str, ...]
    signed: tuple[str, ...]
    target_kind: str
    classes: tuple[str, ...] = ()
    configs: dict[str, ComponentConfig] = field(default_factory=dict)   # role -> config

    @property
    def usable(self) -> pl.Series:
        """ Rows a model can train/test on: label ok and weighted. """
        return (self.frame["status"] == "ok") & self.frame["weight"].is_not_null()

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(sorted(self.frame["symbol"].unique().to_list()))

    @property
    def strategy_id(self) -> str:
        ids = self.frame["strategy_id"].unique().to_list()
        return ids[0] if len(ids) == 1 else ",".join(sorted(ids))

    def __len__(self) -> int:
        return self.frame.height

    def describe(self) -> pl.DataFrame:
        """ Rows per year: labels, usable, mean target (where numeric). """
        f = self.frame.with_columns(self.usable.alias("usable"))
        return (f.group_by(pl.col("t0").dt.year().alias("year"))
                .agg(pl.len().alias("labels"), pl.col("usable").sum(),
                     pl.col("target").filter(pl.col("usable")).cast(pl.Float64).mean().alias("mean_target"))
                .sort("year"))


#!================================================================================(80)
#! quotes
#!--------------------------------------------------------------------------------(80)
def quote_costs(rows: pl.DataFrame, bars: pl.DataFrame, interval: str = "1HOUR") -> pl.DataFrame:
    """ rows (symbol, t0, t1) + mid_t0, entry_cost, exit_cost from bars with QUOTE_COLUMNS. """
    width = timedelta(seconds=INTERVALS[interval].seconds)
    q = bars.select(*QUOTE_COLUMNS).sort("time").with_columns(
        (pl.col("time") + width).alias("close_time"),
        ((pl.col("ask_close") - pl.col("bid_close")) / 2 / pl.col("mid_close")).alias("half_close"),
        (pl.col("spread_mean") / 2 / pl.col("mid_close")).alias("half_mean"),
    )
    out = rows.with_row_index("_r")
    entry = q.select(pl.col("close_time").alias("t0"), pl.col("mid_close").alias("mid_t0"),
                     pl.col("half_close").alias("entry_cost"))
    out = out.join(entry, on="t0", how="left")
    on_close = q.select(pl.col("close_time").alias("t1"), pl.col("half_close").alias("_exit_close"))
    out = out.join(on_close, on="t1", how="left")
    inside = (out.filter(pl.col("t1").is_not_null()).select("_r", "t1").sort("t1")
              .join_asof(q.select("time", "close_time", "half_mean").sort("time"), left_on="t1",
                         right_on="time", strategy="backward", check_sortedness=False)
              .filter(pl.col("t1") < pl.col("close_time")).select("_r", pl.col("half_mean").alias("_exit_mean")))
    out = out.join(inside, on="_r", how="left")
    return (out.with_columns(pl.coalesce("_exit_close", "_exit_mean").alias("exit_cost"))
            .sort("_r").drop("_r", "_exit_close", "_exit_mean"))


#!================================================================================(80)
#! assembly
#!--------------------------------------------------------------------------------(80)
def _frame_and_config(x: Preview | tuple[pl.DataFrame, ComponentConfig]) -> tuple[pl.DataFrame, ComponentConfig]:
    if isinstance(x, Preview):
        return x.frame, x.config
    frame, cfg = x
    return frame, cfg


def make_dataset(
    labels: Preview | tuple[pl.DataFrame, ComponentConfig],
    weights: Preview | tuple[pl.DataFrame, ComponentConfig],
    features: Sequence[Preview | tuple[pl.DataFrame, ComponentConfig]] = (),
    *,
    quotes: pl.DataFrame | None = None,
    quote_interval: str = "1HOUR",
    tolerance: timedelta = timedelta(hours=1),
) -> Dataset:
    lab, lab_cfg = _frame_and_config(labels)
    w, w_cfg = _frame_and_config(weights)
    if set(w["event_id"]) != set(lab["event_id"]):
        raise ValueError("weights and labels cover different events (built from other labels?)")
    frame = lab.select(*LABEL_COLUMNS).join(w.select("event_id", *WEIGHT_COLUMNS), on="event_id", how="left")

    names: list[str] = []
    signed: list[str] = []
    configs: dict[str, ComponentConfig] = {"labels": lab_cfg, "weights": w_cfg}
    for item in features:
        long, cfg = _frame_and_config(item)
        if not isinstance(cfg, FeatureGroupConfig):
            raise TypeError(f"{cfg.typeid()} isn't a feature group")
        if dup := set(cfg.names()) & set(names):
            raise ValueError(f"feature names in more than one group: {sorted(dup)}")
        wide = to_wide(long, cfg.specs())
        frame = features_at(frame, wide, tolerance=tolerance).rename({"feature_time": f"{cfg.name}_time"})
        names += cfg.names()
        signed += cfg.signed_names()
        configs[f"features.{cfg.name}"] = cfg

    if quotes is not None:
        frame = quote_costs(frame, quotes, quote_interval)
    tk = lab_cfg.target_kind() if hasattr(lab_cfg, "target_kind") else "binary"
    classes = tuple(lab_cfg.classes()) if hasattr(lab_cfg, "classes") else ()
    return Dataset(frame.sort("t0", "event_id"), tuple(names), tuple(signed), tk, classes, configs)


def _stored(research: Research, kind: Kind, key: str, ds: SymbolKey) -> tuple[pl.DataFrame, ComponentConfig]:
    metas = read_metas(research, kind, key, ds)
    if not metas:
        raise FileNotFoundError(f"no {kind.value} artifact key={key} for {ds}")
    frame, _ = read_artifact(research, kind, key, ds)
    return frame, components.from_payload(metas[0].typeid, metas[0].config)


def load_dataset(research: Research, source: DataSource, ds: SymbolKey, *, labels: str, weights: str,
                 features: Sequence[str] = (), quote_interval: str = "1HOUR") -> Dataset:
    """ make_dataset from stored artifact keys; quotes loaded through `source`. """
    quotes = source.load(Bars(quote_interval, QUOTE_COLUMNS[1:]), ds).frame
    return make_dataset(_stored(research, Kind.LABELER, labels, ds),
                        _stored(research, Kind.WEIGHTING, weights, ds),
                        [_stored(research, Kind.FEATURE_GROUP, k, ds) for k in features],
                        quotes=quotes, quote_interval=quote_interval)


def concat_datasets(parts: Sequence[Dataset]) -> Dataset:
    """ One pooled dataset from per-symbol datasets built with the same configs. """
    if not parts:
        raise ValueError("no datasets")
    first = parts[0]
    hashes = {r: c.config_hash() for r, c in first.configs.items()}
    for p in parts[1:]:
        if (p.features, p.signed, p.target_kind, p.classes) != (first.features, first.signed,
                                                                first.target_kind, first.classes):
            raise ValueError("datasets differ in features or target; pool only identical configs")
        if {r: c.config_hash() for r, c in p.configs.items()} != hashes:
            raise ValueError("datasets were built from different component configs")
    syms = [s for p in parts for s in p.symbols]
    if len(set(syms)) != len(syms):
        raise ValueError(f"a symbol appears in more than one dataset: {syms}")
    frame = pl.concat([p.frame for p in parts], how="diagonal_relaxed").sort("t0", "symbol", "event_id")
    return Dataset(frame, first.features, first.signed, first.target_kind, first.classes, dict(first.configs))
