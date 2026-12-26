#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p05_wicktator: the weekly trainer (logic; the app is notebooks/n02_trainer.marimo.py)

A training week runs from Friday 21:00 UTC (the weekend close: everything up to
here is visible) to the next Friday 21:00. The trainee reads the eight currency
indices up to the cutoff and picks a bias per currency (+1 / 0 / -1). Then the
week is revealed: his calls posted during it, what each index did, and both
scores. His calls aren't the answer key (p05's tests found no edge in them):
price is, for both of you.

    weeks = training_weeks(setups, calls)               # [Week], the weeks he posted in
    lvl   = index_levels(closes)                        # hourly level per currency (manual.common.strength)
    c     = candles(lvl, "EUR", "1d", until=wk.cutoff)  # index candles for the chart
    out   = week_outcome(lvl, wk)                       # move per currency over the week, bp and z
    his   = his_bias(calls, wk)                         # his last call per currency posted in the week
    sc    = score(picks, his, out)                      # per currency: you vs him vs price
    j = Journal(path); j.record(wk, picks, note); j.scorecard()

Scores: a pick of +1 / -1 scores `pick x z` (the week's move in units of the
index's trailing volatility x sqrt(bars)) and counts as a hit when the move went
that way; 0 ("no view") scores nothing and isn't counted. A pick isn't rewarded
for being bold, only for being right in proportion to the move.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from fxtlab.apps.research.manual.common.bars import resample_bars
from fxtlab.apps.research.manual.common.strength import MAJORS, StrengthConfig, pair_returns, strength_returns

__all__ = [
    "BIAS", "Week", "week_of", "training_weeks", "index_levels", "candles", "week_outcome", "his_bias",
    "his_setups", "score", "Journal",
]

BIAS: dict[int, str] = {1: "bullish", 0: "no view", -1: "bearish"}
CUTOFF_WEEKDAY, CUTOFF_HOUR = 5, 21          # Friday 21:00 UTC
VOL_BARS = 20 * 24


#!================================================================================(80)
#! weeks
#!--------------------------------------------------------------------------------(80)
@dataclass(frozen=True)
class Week:
    cutoff: datetime          # Friday 21:00 UTC: the trainee sees data up to here

    @property
    def end(self) -> datetime:
        return self.cutoff + timedelta(days=7)

    @property
    def label(self) -> str:
        monday = self.cutoff + timedelta(days=3)
        return f"w/c {monday:%Y-%m-%d}"

    @property
    def key(self) -> str:
        return self.cutoff.strftime("%Y-%m-%d")


def week_of(t: datetime) -> Week:
    """ The training week whose window [cutoff, cutoff + 7d) contains t. """
    t = t.astimezone(UTC)
    back = (t.isoweekday() - CUTOFF_WEEKDAY) % 7
    c = (t - timedelta(days=back)).replace(hour=CUTOFF_HOUR, minute=0, second=0, microsecond=0)
    if c > t:
        c -= timedelta(days=7)
    return Week(c)


def training_weeks(setups: pl.DataFrame, calls: pl.DataFrame) -> list[Week]:
    times = pl.concat([setups.select("time"), calls.select("time")])["time"].to_list()
    return sorted({week_of(t) for t in times}, key=lambda w: w.cutoff)


#!================================================================================(80)
#! indices + charts
#!--------------------------------------------------------------------------------(80)
def index_levels(closes: pl.DataFrame, cfg: StrengthConfig | None = None) -> pl.DataFrame:
    """ time (bar open), close_time, and 100 x exp(cumulative strength) per currency, hourly. """
    cfg = cfg or StrengthConfig()
    st = strength_returns(pair_returns(closes), cfg)
    return st.select(
        "time", (pl.col("time") + timedelta(hours=1)).alias("close_time"),
        *[(100 * pl.col(c).fill_null(0.0).cum_sum().exp()).alias(c) for c in cfg.currencies],
    )


def candles(series: pl.DataFrame, col: str, every: str = "1d", *, since: datetime | None = None,
            until: datetime | None = None) -> pl.DataFrame:
    """ Candles of one column of an hourly frame (time = bar open). Each hourly bar is
        open = previous close, close = its value; candles group them on the FX day (22:00 UTC).
        Only bars that have closed by `until` are used, so a chart cut at the cutoff never peeks. """
    s = series.sort("time").select("time", pl.col(col).alias("close"))
    s = s.with_columns(pl.col("close").shift(1).fill_null(pl.col("close")).alias("open"))
    s = s.with_columns(pl.max_horizontal("open", "close").alias("high"), pl.min_horizontal("open", "close").alias("low"))
    if until is not None:
        s = s.filter(pl.col("time") + timedelta(hours=1) <= until)
    if since is not None:
        s = s.filter(pl.col("time") >= since)
    return resample_bars(s.select("time", "open", "high", "low", "close"), every, offset="-2h").drop(
        "base_first", "base_last")


def week_outcome(levels: pl.DataFrame, week: Week, currencies: tuple[str, ...] = MAJORS) -> pl.DataFrame:
    """ Per currency: the index move from the last close at or before the cutoff to the last close at
        or before the week's end, in bp and as z (trailing 20-day hourly vol x sqrt(bars)). """
    lv = levels.sort("close_time")
    ct = lv["close_time"].dt.cast_time_unit("us").dt.epoch("us").to_numpy()
    i = int(np.searchsorted(ct, int(week.cutoff.timestamp() * 1e6), side="right")) - 1
    j = int(np.searchsorted(ct, int(week.end.timestamp() * 1e6), side="right")) - 1
    rows = []
    for c in currencies:
        if i < 1 or j <= i or c not in lv.columns:
            rows.append({"currency": c, "move_bp": None, "z": None})
            continue
        logv = np.log(lv[c].to_numpy().astype(float))
        r = np.diff(logv[max(0, i - VOL_BARS):i + 1])
        vol = float(np.std(r, ddof=1)) if len(r) > 2 else float("nan")
        move = logv[j] - logv[i]
        z = move / (vol * math.sqrt(j - i)) if vol > 0 else float("nan")
        rows.append({"currency": c, "move_bp": move * 1e4, "z": z})
    return pl.DataFrame(rows, schema={"currency": pl.String, "move_bp": pl.Float64, "z": pl.Float64})


#!================================================================================(80)
#! his calls in a week
#!--------------------------------------------------------------------------------(80)
def _in(df: pl.DataFrame, week: Week) -> pl.DataFrame:
    return df.filter((pl.col("time") >= week.cutoff) & (pl.col("time") < week.end))


def his_bias(calls: pl.DataFrame, week: Week) -> pl.DataFrame:
    """ currency, bias, time: his last index call per currency posted during the week (neutral included). """
    return _in(calls, week).sort("time").group_by("currency").agg(pl.col("bias").last(), pl.col("time").last()).sort("currency")


def his_setups(setups: pl.DataFrame, week: Week) -> pl.DataFrame:
    return _in(setups, week).sort("time").select("time", "symbol", "side", "code")


#!================================================================================(80)
#! scoring
#!--------------------------------------------------------------------------------(80)
def score(picks: dict[str, int], his: pl.DataFrame, outcome: pl.DataFrame) -> pl.DataFrame:
    """ currency, you, him, move_bp, z, you_z (pick x z), him_z, you_hit, him_hit (null where there's no call). """
    h = dict(his.select("currency", "bias").iter_rows()) if his.height else {}
    rows = []
    for r in outcome.iter_rows(named=True):
        c, z = r["currency"], r["z"]
        you, him = picks.get(c, 0), h.get(c)

        def pts(p, z=z):
            return None if p in (None, 0) or z is None or not math.isfinite(z) else p * z
        rows.append({"currency": c, "you": you, "him": him, "move_bp": r["move_bp"], "z": z,
                     "you_z": pts(you), "him_z": pts(him),
                     "you_hit": None if pts(you) is None else pts(you) > 0,
                     "him_hit": None if pts(him) is None else pts(him) > 0})
    return pl.DataFrame(rows, schema={"currency": pl.String, "you": pl.Int8, "him": pl.Int8, "move_bp": pl.Float64,
                                      "z": pl.Float64, "you_z": pl.Float64, "him_z": pl.Float64,
                                      "you_hit": pl.Boolean, "him_hit": pl.Boolean})


#!================================================================================(80)
#! journal (private: data/trainer/)
#!--------------------------------------------------------------------------------(80)
JOURNAL_SCHEMA: dict[str, pl.DataType] = {
    "week": pl.String(), "currency": pl.String(), "you": pl.Int8(), "him": pl.Int8(), "move_bp": pl.Float64(),
    "z": pl.Float64(), "you_z": pl.Float64(), "him_z": pl.Float64(), "you_hit": pl.Boolean(),
    "him_hit": pl.Boolean(), "note": pl.String(), "answered": pl.Datetime("us", "UTC"),
}


class Journal:
    """ Your answers, one row per (week, currency); answering a week again replaces it. """

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> pl.DataFrame:
        if not self.path.exists():
            return pl.DataFrame(schema=JOURNAL_SCHEMA)
        return pl.read_parquet(self.path)

    def record(self, week: Week, scored: pl.DataFrame, note: str = "") -> pl.DataFrame:
        new = scored.with_columns(pl.lit(week.key).alias("week"), pl.lit(note).alias("note"),
                                  pl.lit(datetime.now(UTC)).cast(pl.Datetime("us", "UTC")).alias("answered"))
        new = new.select([pl.col(c).cast(t) for c, t in JOURNAL_SCHEMA.items()])
        old = self.load().filter(pl.col("week") != week.key)
        out = pl.concat([old, new]).sort("week", "currency")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        out.write_parquet(self.path)
        return out

    def answered(self) -> set[str]:
        return set(self.load()["week"].unique().to_list())

    def scorecard(self) -> pl.DataFrame:
        """ You vs him: calls made, hit rate, mean z per call; and on the currency-weeks you both called. """
        j = self.load()
        if j.height == 0:
            return pl.DataFrame()
        rows = []
        for who in ("you", "him"):
            d = j.filter(pl.col(f"{who}_z").is_not_null())
            rows.append({"who": who, "scope": "all calls", "weeks": d["week"].n_unique(), "calls": d.height,
                         "hit_rate": d[f"{who}_hit"].mean(), "mean_z": d[f"{who}_z"].mean()})
        both = j.filter(pl.col("you_z").is_not_null() & pl.col("him_z").is_not_null())
        for who in ("you", "him"):
            rows.append({"who": who, "scope": "both called", "weeks": both["week"].n_unique(), "calls": both.height,
                         "hit_rate": both[f"{who}_hit"].mean() if both.height else None,
                         "mean_z": both[f"{who}_z"].mean() if both.height else None})
        agree = both.filter(pl.col("you") == pl.col("him")).height
        out = pl.DataFrame(rows)
        return out.with_columns(pl.lit(agree / both.height if both.height else None).alias("agreement"))
