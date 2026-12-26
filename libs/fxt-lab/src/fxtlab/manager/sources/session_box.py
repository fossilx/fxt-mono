#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources.session_box`: session box breakout (Asian range / London open)

    cfg   = SessionBoxConfig()                       # 19:00 -> 02:00 New York box, entries until 07:00
    boxes = session_boxes(md, cfg)                   # one row per session: the box and its first breaks
    props = session_box_proposals(md, cfg)           # proposals for run_policy

Run them with a clock exit so every trade is flat by a set local time:

    res = run_policy(props, md, SessionExit(start="02:00", end="12:00"), BrokerConfig(decision_minutes=15))

A session is the stretch around one local day: the box window [box_start, box_end)
before it, the trade window [box_end, trade_end) after it. Times are local to `tz`,
so the box follows the market through DST. A session is dated by the local date of
box_end.

The box (mid prices, from 1MIN bars)
    range       high / low of the box window
    symmetric   last mid close before box_end +- box_atr x ATR / 2 (hourly ATR known at box_end)
Sessions where fewer than `min_coverage` of the box window's minutes have a bar
(holidays, data gaps) are skipped, and so are boxes outside [min_box_atr, max_box_atr]
ATRs tall when those are set.

The break (fires at a bar close inside the trade window; the broker fills at the next quote)
    touch   a 1MIN bar's mid high goes above the box (long) / mid low below it (short).
            Fires at that minute's close, so the fill is up to a minute after the touch:
            a little worse than a resting stop order at the edge. A minute that pierces
            both sides is ambiguous and fires nothing.
    close   a `close_minutes` bar (clock-aligned, e.g. 15m) closes above / below the box.
With `first_only` there's one trade per session (the first break); otherwise the first
break each way.

The trade, with d = +1 for a break up, -1 down, E = the broken edge, h = box height:
    side_rule   follow: side = d     fade: side = -d     random: a coin flip per break
                (the control: same times, same stops, no direction from the break)
    stop        E - side x stop_box x h    follow: stop_box=1 is the opposite edge, 0.5 the middle
                                           fade:   stop_box x h beyond the broken edge
    take-profit E + side x tp_box x h      (none when tp_box is None; `target_price` = the same)
The broker enforces its own minimum stop distance (BrokerConfig.min_stop_atr / min_stop_bp);
a box stop closer than that is replaced (episodes' `stop_source` says which).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import AfterValidator, Field, model_validator

from ..clock import DAY_MINUTES, check_clock, clock_minutes, span_minutes
from ..market import MarketData, atr_table
from .base import SourceConfig, finish_proposals
from .random_entry import _uniform

__all__ = ["SessionBoxConfig", "session_boxes", "session_box_proposals"]

Clock = Annotated[str, AfterValidator(check_clock)]
_UTC = pl.Datetime("us", "UTC")


class SessionBoxConfig(SourceConfig):
    kind: Literal["session_box"] = "session_box"
    tz: str = "America/New_York"
    box_start: Clock = "19:00"
    box_end: Clock = "02:00"
    #: last time a break can fire (a bar closing at trade_end still counts)
    trade_end: Clock = "07:00"

    box: Literal["range", "symmetric"] = "range"
    #: symmetric box: full height in ATRs
    box_atr: float = Field(1.0, gt=0)
    atr_bars: int = Field(20, ge=1)
    min_coverage: float = Field(0.8, ge=0, le=1)
    min_box_atr: float | None = Field(None, gt=0)
    max_box_atr: float | None = Field(None, gt=0)

    entry: Literal["touch", "close"] = "close"
    close_minutes: int = Field(15, ge=1, le=240)
    first_only: bool = True

    side_rule: Literal["follow", "fade", "random"] = "follow"
    seed: int = Field(0, ge=0)
    stop_box: float = Field(1.0, gt=0)
    tp_box: float | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _check(self) -> SessionBoxConfig:
        box_len, trade_len = self.box_minutes, self.trade_minutes
        if box_len == 0 or trade_len == 0:
            raise ValueError("box_start, box_end and trade_end must differ")
        if box_len + trade_len > DAY_MINUTES:
            raise ValueError("the box and trade windows together must fit in 24 hours")
        if DAY_MINUTES % self.close_minutes:
            raise ValueError("close_minutes must divide a day (1440)")
        if self.min_box_atr and self.max_box_atr and self.min_box_atr >= self.max_box_atr:
            raise ValueError("min_box_atr must be < max_box_atr")
        return self

    @property
    def box_minutes(self) -> int:
        return span_minutes(clock_minutes(self.box_start), clock_minutes(self.box_end))

    @property
    def trade_minutes(self) -> int:
        return span_minutes(clock_minutes(self.box_end), clock_minutes(self.trade_end))

    @property
    def label(self) -> str:
        box = "range" if self.box == "range" else f"sym{self.box_atr:g}"
        entry = "touch" if self.entry == "touch" else f"close{self.close_minutes}"
        tp = "" if self.tp_box is None else f"_tp{self.tp_box:g}"
        rnd = f"_s{self.seed}" if self.side_rule == "random" else ""
        return (f"box_{self.box_start.replace(':', '')}-{self.box_end.replace(':', '')}_{box}_{entry}"
                f"_{self.side_rule}{rnd}_sl{self.stop_box:g}{tp}")


#!================================================================================(80)
#! boxes
#!--------------------------------------------------------------------------------(80)
def _local_to_utc(date_col: str, minutes: int, tz: str) -> pl.Expr:
    """ session date + `minutes` (may be negative or past 24h) as local wall time -> UTC. """
    return (
        (pl.col(date_col).cast(pl.Datetime("us")) + pl.duration(minutes=minutes))
        .dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null")
        .dt.convert_time_zone("UTC")
    )


def _tagged_minutes(md: MarketData, cfg: SessionBoxConfig) -> pl.DataFrame:
    """ Minute bars (mid) inside a box or trade window, with their session and window. """
    be = clock_minutes(cfg.box_end)
    box_len, trade_len = cfg.box_minutes, cfg.trade_minutes
    local = pl.col("time").dt.convert_time_zone(cfg.tz).dt.replace_time_zone(None)
    tod = local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute().cast(pl.Int32)
    rel = (tod - be + DAY_MINUTES) % DAY_MINUTES
    mid = lambda x: ((pl.col(f"bid_{x}") + pl.col(f"ask_{x}")) / 2).alias(f"mid_{x}")
    return (
        md.minutes.select("time", mid("high"), mid("low"), mid("close"), rel.alias("_rel"),
                          (local - pl.duration(minutes=be - box_len)).dt.date().alias("session"))
        .with_columns(
            pl.when(pl.col("_rel") >= DAY_MINUTES - box_len).then(pl.lit("box"))
            .when(pl.col("_rel") < trade_len).then(pl.lit("trade"))
            .otherwise(None).alias("window")
        )
        .drop_nulls("window")
        .drop("_rel")
    )


def _breaks(trade: pl.DataFrame, cfg: SessionBoxConfig) -> pl.DataFrame:
    """ session, time (the bar close a break fires at), direction (+1 / -1) for every break bar. """
    if cfg.entry == "touch":
        bars = trade.with_columns((pl.col("time") + pl.duration(minutes=1)).alias("time"))
        up, down = pl.col("mid_high") > pl.col("box_high"), pl.col("mid_low") < pl.col("box_low")
    else:
        n = cfg.close_minutes
        bars = (
            trade.sort("session", "time")
            .group_by_dynamic("time", every=f"{n}m", group_by="session", closed="left", label="left")
            .agg(pl.col("mid_close").last(), pl.col("box_high").first(), pl.col("box_low").first(),
                 pl.col("trade_end").first())
            .with_columns((pl.col("time") + pl.duration(minutes=n)).alias("time"))
        )
        up, down = pl.col("mid_close") > pl.col("box_high"), pl.col("mid_close") < pl.col("box_low")
    return (
        bars.filter(pl.col("time") <= pl.col("trade_end"))
        .with_columns(pl.when(up & ~down).then(1).when(down & ~up).then(-1).otherwise(0)
                      .cast(pl.Int8).alias("direction"))
        .filter(pl.col("direction") != 0)
        .select("session", "time", "direction")
        .sort("session", "time")
    )


def session_boxes(md: MarketData, cfg: SessionBoxConfig) -> pl.DataFrame:
    """ One row per session with a usable box:

            session                    date      local date of box_end
            box_start, box_end         UTC       the box window
            trade_end                  UTC       last time a break can fire
            box_high, box_low, height  f64       the box (mid prices)
            atr, height_atr, height_pips         hourly ATR known at box_end, height in ATRs / pips
            coverage                   f64       share of the box window's minutes with a bar
            up_time, down_time         UTC?      first break up / down in the trade window (null if none)
    """
    be = clock_minutes(cfg.box_end)
    tagged = _tagged_minutes(md, cfg)
    boxes = (
        tagged.filter(pl.col("window") == "box").sort("time")
        .group_by("session", maintain_order=True)
        .agg(pl.col("mid_high").max().alias("range_high"), pl.col("mid_low").min().alias("range_low"),
             pl.col("mid_close").last().alias("last_close"), pl.len().alias("_n"))
        .with_columns(
            _local_to_utc("session", be - cfg.box_minutes, cfg.tz).alias("box_start"),
            _local_to_utc("session", be, cfg.tz).alias("box_end"),
            _local_to_utc("session", be + cfg.trade_minutes, cfg.tz).alias("trade_end"),
            (pl.col("_n") / cfg.box_minutes).alias("coverage"),
        )
        .drop_nulls("box_end")
        .sort("box_end")
    )
    atr = atr_table(md.hours, cfg.atr_bars, 1).with_columns(pl.col("close_time").cast(_UTC)).sort("close_time")
    boxes = boxes.with_columns(pl.col("box_end").cast(_UTC)).join_asof(
        atr, left_on="box_end", right_on="close_time", strategy="backward").drop("close_time")

    if cfg.box == "range":
        hi, lo = pl.col("range_high"), pl.col("range_low")
    else:
        half = cfg.box_atr * pl.col("atr") / 2
        hi, lo = pl.col("last_close") + half, pl.col("last_close") - half
    boxes = (
        boxes.with_columns(hi.alias("box_high"), lo.alias("box_low"))
        .with_columns((pl.col("box_high") - pl.col("box_low")).alias("height"))
        .with_columns((pl.col("height") / pl.col("atr")).alias("height_atr"),
                      (pl.col("height") / md.pip).alias("height_pips"))
        .filter(pl.col("coverage") >= cfg.min_coverage, pl.col("atr").is_not_null(), pl.col("height") > 0)
    )
    if cfg.min_box_atr is not None:
        boxes = boxes.filter(pl.col("height_atr") >= cfg.min_box_atr)
    if cfg.max_box_atr is not None:
        boxes = boxes.filter(pl.col("height_atr") <= cfg.max_box_atr)

    trade = tagged.filter(pl.col("window") == "trade").join(
        boxes.select("session", "box_high", "box_low", "trade_end"), on="session", how="inner")
    brk = _breaks(trade, cfg)
    first = brk.group_by("session", "direction").agg(pl.col("time").min())
    firsts = (
        first.filter(pl.col("direction") == 1).select("session", pl.col("time").alias("up_time"))
        .join(first.filter(pl.col("direction") == -1).select("session", pl.col("time").alias("down_time")),
              on="session", how="full", coalesce=True)
    )
    return (
        boxes.join(firsts, on="session", how="left")
        .select("session", "box_start", "box_end", "trade_end", "box_high", "box_low", "height", "atr",
                "height_atr", "height_pips", "coverage", "up_time", "down_time")
        .sort("session")
    )


#!================================================================================(80)
#! proposals
#!--------------------------------------------------------------------------------(80)
def session_box_proposals(md: MarketData, cfg: SessionBoxConfig) -> pl.DataFrame:
    """ Proposals at the first break(s) of each session's box (see the module docstring). """
    boxes = session_boxes(md, cfg)
    brk = pl.concat([
        boxes.select("session", pl.col("up_time").alias("time"), pl.lit(1, dtype=pl.Int8).alias("direction"),
                     pl.col("box_high").alias("edge"), "height"),
        boxes.select("session", pl.col("down_time").alias("time"), pl.lit(-1, dtype=pl.Int8).alias("direction"),
                     pl.col("box_low").alias("edge"), "height"),
    ]).drop_nulls("time").sort("time")
    if cfg.first_only:
        brk = brk.group_by("session", maintain_order=True).first()

    t_us = brk["time"].dt.epoch("us").to_numpy()
    if cfg.side_rule == "follow":
        side = brk["direction"].to_numpy()
    elif cfg.side_rule == "fade":
        side = -brk["direction"].to_numpy()
    else:
        side = np.where(_uniform(cfg.seed, 3, t_us) < 0.5, 1, -1)
    out = brk.with_columns(pl.Series("side", side, dtype=pl.Int8))
    s, e, h = pl.col("side"), pl.col("edge"), pl.col("height")
    tp = pl.lit(None, dtype=pl.Float64) if cfg.tp_box is None else e + s * cfg.tp_box * h
    return finish_proposals(
        out.select("time", "side", (e - s * cfg.stop_box * h).alias("stop_loss"), tp.alias("take_profit"),
                   tp.alias("target_price")),
        cfg, md.symbol,
    )
