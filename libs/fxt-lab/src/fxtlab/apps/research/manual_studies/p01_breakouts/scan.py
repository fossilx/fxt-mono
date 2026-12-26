#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: time-of-day scan

The n01 study looks at one open time in depth. The scan asks the question
before that: *which* times of day are worth a study? It treats every slot of
the day (every 15 min by default, in a chosen time zone) as a candidate open
and measures the same few things at each, for each weekday too:

    cfg  = ScanConfig(symbols=("GBPJPY", "EURUSD"), tz="Europe/London", step=15)
    sc   = run_scan(lake, cfg)              # or scan_from_bars(bars, cfg)
    sc.slots                                # descriptive table: one row per symbol, weekday, slot, split
    sc.tests                                # one row per symbol, weekday, slot and hypothesis
    sc.placebo()                            # the same tests on shuffled days: the noise floor
    sc.results().save(dir)                  # StudyResults, like the n01 study

Per (day, slot), with t0 = the slot time (local), W = pre_minutes, H = post_minutes:

    pre_ret, pre_range       pips over [t0 - W, t0); the pre window is also the box
    post_ret, post_range     pips over [t0, t0 + H)
    post_mfe, post_mae       best / worst excursion from the entry (close just before t0)
    brk_side, brk_follow     first break of the box within H (+1 up, -1 down, 0 none / same minute),
                             and where price is at t0 + H beyond the break level (pips, signed)
    atr_pips, spread_pips    daily ATR (previous `atr_days` days), the spread at t0

Activity (range, expansion = post range / pre range, P(range >= big_pips)) is
descriptive: intraday volatility seasonality is real and well known, the
interesting part is *where* it starts. Three hypotheses are tested per slot:

    drift          mean post_ret != 0                    (does price tend to go one way after this time?)
    continuation   sign(post) agrees with sign(pre) more or less often than chance
    box_break      mean brk_follow != 0                  (does a break of the pre box carry on, or fail?)

p-values here are normal approximations (thousands of tests; permutations
would be slow), so the placebo run is the check that they are calibrated:
shuffled days should give ~uniform p-values and almost no passes.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field, field_validator

from fxtlake.core.hashing import content_hash
from fxtlake.paths import Lake

from ..common.bars import daily_atr, load_minute_bars, pip_size
from ..common.results import StudyResults
from ..common.stats import bh_adjust, norm_sf
from .analysis import _verdict, holdout_year

__all__ = [
    "ScanConfig", "SCAN_TYPE", "WEEKDAYS", "build_slots", "slot_table", "scan_tests", "shuffle_days",
    "ScanResult", "scan_from_bars", "run_scan", "load_scan_data", "top_slots",
]

SCAN_TYPE = "manual_studies/breakout_scan@1"
STUDY = "manual_studies/p01_breakouts/scan"
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FAMILIES = ("drift", "continuation", "box_break")


class ScanConfig(BaseModel):
    """ One time-of-day scan (hashed; the hash names the results folder). """
    model_config = ConfigDict(frozen=True, extra="forbid")

    symbols: tuple[str, ...] = ("GBPJPY",)
    years: tuple[int, ...] = ()
    interval: str = "1MIN"
    source: str = "dukascopy"
    market: str = "forex"

    #: slots are wall-clock times in this zone, so a session open stays in one slot across DST
    tz: str = "Europe/London"
    #: minutes between slots: 15 -> 96 slots a day
    step: int = Field(15, ge=1, le=240)
    #: only slots in [first_slot, last_slot] (local "HH:MM"), e.g. to skip the dead Asian night
    first_slot: str = "00:00"
    last_slot: str = "23:59"
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)
    by_weekday: bool = True

    pre_minutes: int = Field(60, ge=5)
    post_minutes: int = Field(60, ge=5)
    big_pips: float = 30.0
    atr_days: int = 14
    min_coverage: float = Field(0.8, gt=0, le=1)

    holdout_from: int | None = None
    fdr: float = Field(0.05, gt=0, lt=1)
    #: a test needs this many days in training to count
    min_n: int = 100
    seed: int = 0

    @field_validator("symbols")
    @classmethod
    def _upper(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if not v:
            raise ValueError("need at least one symbol")
        return tuple(s.upper() for s in v)

    @field_validator("tz")
    @classmethod
    def _tz(cls, v: str) -> str:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(v)
        except (KeyError, ValueError) as e:
            raise ValueError(f"unknown time zone {v!r}") from e
        return v

    @property
    def hash(self) -> str:
        return content_hash(SCAN_TYPE, self.model_dump(mode="json"))

    @property
    def slot_minutes(self) -> list[int]:
        a, b = (_hhmm(self.first_slot), _hhmm(self.last_slot))
        return [m for m in range(0, 1440, self.step) if a <= m <= b]

    def label(self) -> str:
        return (f"{','.join(self.symbols)} · every {self.step} min ({self.tz}) · pre {self.pre_minutes} / "
                f"post {self.post_minutes} min")


def _hhmm(s: str) -> int:
    h, _, m = s.partition(":")
    return int(h) * 60 + int(m)


def slot_label(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


#!================================================================================(80)
#! the long table: one row per (symbol, day, slot)
#!--------------------------------------------------------------------------------(80)
def load_scan_data(lake: Lake, cfg: ScanConfig) -> dict[str, pl.DataFrame]:
    return {s: load_minute_bars(lake, s, cfg.years, interval=cfg.interval, source=cfg.source, market=cfg.market)
            for s in cfg.symbols}


def _dense(bars: pl.DataFrame, tz: str):
    """ Minute arrays on a continuous local timeline: index = local day number * 1440 + local minute. """
    lt = bars["time"].dt.convert_time_zone(tz)
    day = lt.dt.date()
    d0 = day.min()
    di = (day - d0).dt.total_days().to_numpy().astype(np.int64)
    pos = di * 1440 + (lt.dt.hour().cast(pl.Int64) * 60 + lt.dt.minute().cast(pl.Int64)).to_numpy()
    n = (int(di.max()) + 2) * 1440
    arrs = {}
    for k in ("open", "high", "low", "close", "spread"):
        a = np.full(n, np.nan)
        if k in bars.columns:
            a[pos] = bars[k].to_numpy().astype(float)
        arrs[k] = a
    have = np.isfinite(arrs["close"])
    idx = np.where(have, np.arange(n), 0)
    np.maximum.accumulate(idx, out=idx)
    ff = arrs["close"][idx]
    ff[: int(np.argmax(have))] = np.nan
    return d0, arrs, have, ff


def build_slots(bars: Mapping[str, pl.DataFrame], cfg: ScanConfig) -> pl.DataFrame:
    """ One row per symbol, local day and slot with the pre/post measures (see module docs). """
    W, H = cfg.pre_minutes, cfg.post_minutes
    out = []
    for sym, b in bars.items():
        if b.is_empty():
            continue
        pip = pip_size(sym)
        d0, a, have, ff = _dense(b, cfg.tz)
        ndays = len(ff) // 1440
        days = np.array([d0 + timedelta(days=int(i)) for i in range(ndays)])
        wd = np.array([d.weekday() for d in days])
        keep_day = np.isin(wd, cfg.weekdays)

        atr = daily_atr(b, cfg.atr_days, min_bars=600)
        atr_map = (pl.DataFrame({"date": pl.Series(list(days), dtype=pl.Date)})
                   .join_asof(atr.rename({"date": "d"}), left_on="date", right_on="d", strategy="backward"))
        atr_pips = atr_map["atr"].to_numpy().astype(float) / pip
        med_spread = float(np.nanmedian(a["spread"])) if np.isfinite(a["spread"]).any() else 0.0

        pre_off, post_off = np.arange(-W, 0), np.arange(0, H)
        for s in cfg.slot_minutes:
            d_idx = np.where(keep_day & np.isfinite(atr_pips))[0]
            t0 = d_idx * 1440 + s
            ok = (t0 - W - 1 >= 0) & (t0 + H < len(ff))
            d_idx, t0 = d_idx[ok], t0[ok]
            if not len(t0):
                continue
            pre_w, post_w = t0[:, None] + pre_off, t0[:, None] + post_off
            cov = np.minimum(have[pre_w].mean(1), have[post_w].mean(1))
            ok = (cov >= cfg.min_coverage) & np.isfinite(ff[t0 - 1]) & np.isfinite(ff[t0 - W - 1])
            d_idx, t0, pre_w, post_w = d_idx[ok], t0[ok], pre_w[ok], post_w[ok]
            if not len(t0):
                continue
            entry = ff[t0 - 1]
            box_hi, box_lo = np.nanmax(a["high"][pre_w], 1), np.nanmin(a["low"][pre_w], 1)
            ph, pl_ = a["high"][post_w], a["low"][post_w]
            post_hi, post_lo = np.nanmax(ph, 1), np.nanmin(pl_, 1)
            end = ff[t0 + H - 1]
            cum_hi, cum_lo = np.fmax.accumulate(ph, axis=1), np.fmin.accumulate(pl_, axis=1)
            up_b, dn_b = cum_hi > box_hi[:, None], cum_lo < box_lo[:, None]
            iu = np.where(up_b.any(1), up_b.argmax(1), H)
            idn = np.where(dn_b.any(1), dn_b.argmax(1), H)
            side = np.where(iu == idn, 0, np.where(iu < idn, 1, -1))
            level = np.where(side > 0, box_hi, box_lo)
            follow = np.where(side != 0, side * (end - level) / pip, np.nan)
            spread = a["spread"][t0]
            spread = np.where(np.isfinite(spread), spread, med_spread) / pip
            dd = days[d_idx]
            out.append(pl.DataFrame({
                "symbol": sym, "date": pl.Series(list(dd), dtype=pl.Date), "year": [d.year for d in dd], "weekday": [WEEKDAYS[d.weekday()] for d in dd],
                "slot": s, "slot_label": slot_label(s),
                "atr_pips": atr_pips[d_idx], "spread_pips": spread,
                "pre_ret": (entry - ff[t0 - W - 1]) / pip, "pre_range": (box_hi - box_lo) / pip,
                "post_ret": (end - entry) / pip, "post_range": (post_hi - post_lo) / pip,
                "post_mfe": (post_hi - entry) / pip, "post_mae": (post_lo - entry) / pip,
                "brk_side": side.astype(np.int8), "brk_min": np.where(side > 0, iu, idn).astype(float) + 1,
                "brk_follow": follow,
            }))
    if not out:
        return pl.DataFrame()
    fr = pl.concat(out)
    hy = holdout_year(fr["year"].unique().to_list(), cfg)
    return fr.with_columns(
        pl.when(pl.lit(hy is not None) & (pl.col("year") >= (hy or 0))).then(pl.lit("test"))
        .otherwise(pl.lit("train")).alias("split"),
        pl.when(pl.col("brk_side") != 0).then(pl.col("brk_min")).otherwise(None).alias("brk_min"),
        pl.col("brk_follow").fill_nan(None),
    )


def shuffle_days(fr: pl.DataFrame, seed: int = 1) -> pl.DataFrame:
    """ Placebo: the post-t0 columns move, together, to random other days within each (symbol, slot).

        The pre window, the weekday, the split and the year stay put, so every
        link between "before" and "after", or "this weekday" and "after", is
        broken while each slot keeps its own distribution of outcomes.
    """
    post = ["post_ret", "post_range", "post_mfe", "post_mae", "brk_side", "brk_min", "brk_follow"]
    rng = np.random.default_rng(seed)
    fr = fr.with_columns(pl.Series("_r", rng.random(fr.height)))
    return fr.with_columns([pl.col(c).sort_by("_r").over("symbol", "slot") for c in post]).drop("_r")


#!================================================================================(80)
#! aggregation
#!--------------------------------------------------------------------------------(80)
def _with_all_weekdays(fr: pl.DataFrame, cfg: ScanConfig) -> pl.DataFrame:
    allw = fr.with_columns(pl.lit("all").alias("weekday"))
    return pl.concat([allw, fr]) if cfg.by_weekday else allw


def _aggs(cfg: ScanConfig) -> list[pl.Expr]:
    s, o = pl.col("pre_ret").sign(), pl.col("post_ret").sign()
    valid = (s != 0) & (o != 0)
    brk = pl.col("brk_side") != 0
    return [
        pl.len().alias("n"),
        # activity (descriptive)
        pl.col("post_range").median().alias("range_med"),
        (pl.col("post_range") / pl.col("atr_pips")).median().alias("range_atr_med"),
        (pl.col("post_range") / pl.col("pre_range")).median().alias("expansion_med"),
        (pl.col("post_range") >= cfg.big_pips).mean().alias("p_big"),
        pl.col("spread_pips").mean().alias("spread"),
        (pl.col("post_ret") > 0).mean().alias("p_up"),
        # drift
        pl.col("post_ret").mean().alias("drift_mean"), pl.col("post_ret").std().alias("drift_sd"),
        # continuation
        valid.sum().alias("cont_n"), ((s == o) & valid).sum().alias("cont_k"),
        ((s > 0) & valid).sum().alias("cont_ps"), ((o > 0) & valid).sum().alias("cont_po"),
        (s * pl.col("post_ret")).mean().alias("follow_mean"),
        # box breaks
        brk.mean().alias("p_break"),
        brk.sum().alias("box_n"), pl.col("brk_follow").mean().alias("box_mean"),
        pl.col("brk_follow").std().alias("box_sd"), pl.col("brk_min").median().alias("brk_min_med"),
    ]


def slot_table(fr: pl.DataFrame, cfg: ScanConfig) -> pl.DataFrame:
    """ Descriptive + test inputs per symbol, weekday ("all" or Mon..Fri), slot and split. """
    keys = ["symbol", "weekday", "slot", "slot_label", "split"]
    return _with_all_weekdays(fr, cfg).group_by(keys).agg(_aggs(cfg)).sort(keys)


def _effects(t: pl.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """ family -> (effect, p, n, pnl-per-trade for the spread check), from an aggregated table. """
    def c(name: str) -> np.ndarray:
        return t[name].cast(pl.Float64).fill_null(np.nan).to_numpy()

    out = {}
    with np.errstate(divide="ignore", invalid="ignore"):
        n, m, sd = c("n"), c("drift_mean"), c("drift_sd")
        out["drift"] = (m, _p(m / (sd / np.sqrt(n))), n, np.abs(m))
        cn, ck = c("cont_n"), c("cont_k")
        ps, po = c("cont_ps") / cn, c("cont_po") / cn
        base = ps * po + (1 - ps) * (1 - po)
        eff = ck / cn - base
        out["continuation"] = (eff, _p(eff / np.sqrt(base * (1 - base) / cn)), cn, np.abs(c("follow_mean")))
        bn, bm, bsd = c("box_n"), c("box_mean"), c("box_sd")
        out["box_break"] = (bm, _p(bm / (bsd / np.sqrt(bn))), bn, np.abs(bm))
    return out


def _p(z: np.ndarray) -> np.ndarray:
    """ Two-sided normal p-values; nan where z isn't finite. """
    return np.array([2 * norm_sf(abs(x)) if np.isfinite(x) else np.nan for x in np.asarray(z, float)])


def scan_tests(fr: pl.DataFrame, cfg: ScanConfig) -> pl.DataFrame:
    """ One row per symbol, weekday, slot and family; BH over every row with enough training days. """
    keys = ["symbol", "weekday", "slot", "slot_label"]
    wide = _with_all_weekdays(fr, cfg)
    tr = wide.filter(pl.col("split") == "train").group_by(keys).agg(_aggs(cfg)).sort(keys)
    te = wide.filter(pl.col("split") == "test").group_by(keys).agg(_aggs(cfg))
    te = tr.select(keys).join(te, on=keys, how="left", maintain_order="left")
    yr = wide.filter(pl.col("split") == "train").group_by([*keys, "year"]).agg(_aggs(cfg))

    e_tr, e_te = _effects(tr), _effects(te)
    spread_tr = tr["spread"].cast(pl.Float64).fill_null(np.nan).to_numpy()
    spread_te = te["spread"].cast(pl.Float64).fill_null(np.nan).to_numpy()
    rows = []
    for fam in FAMILIES:
        eff, p, n, pnl = e_tr[fam]
        eff_t, p_t, n_t, pnl_t = e_te[fam]
        p = np.where(n >= cfg.min_n, p, np.nan)
        rows.append(tr.select(keys).with_columns(
            pl.lit(fam).alias("family"),
            pl.Series("n_train", n), pl.Series("effect_train", eff), pl.Series("p_train", p),
            pl.Series("n_test", np.nan_to_num(n_t)), pl.Series("effect_test", eff_t), pl.Series("p_test", p_t),
            pl.Series("net_train", pnl - spread_tr), pl.Series("net_test", pnl_t - spread_te),
        ))
    t = pl.concat(rows)
    # per-year effects on training years -> share with the training sign
    ye = _effects(yr)
    ylong = pl.concat([yr.select(keys).with_columns(pl.lit(f).alias("family"), pl.Series("eff_y", ye[f][0]))
                       for f in FAMILIES])
    t = t.join(ylong.join(t.select(*keys, "family", "effect_train"), on=[*keys, "family"])
               .group_by(*keys, "family").agg(
                   ((pl.col("eff_y").sign() == pl.col("effect_train").sign()) & pl.col("eff_y").is_not_nan())
                   .mean().alias("years_same_sign"), pl.col("eff_y").is_not_nan().sum().alias("n_years")),
               on=[*keys, "family"], how="left")
    t = t.with_columns(pl.Series("q_train", bh_adjust(t["p_train"].to_numpy())),
                       pl.format("{} {}", "slot_label", "weekday").alias("label"))
    verdicts = [_verdict(q if q is not None else math.nan, a, b if b is not None else math.nan,
                         c if c is not None else math.nan, int(n or 0), cfg.fdr)
                for q, a, b, c, n in t.select("q_train", "effect_train", "effect_test", "p_test", "n_test").iter_rows()]
    return (t.with_columns(pl.Series("verdict", verdicts),
                           ((pl.col("net_train") > 0) & (pl.col("net_test").fill_nan(1.0).fill_null(1.0) > 0))
                           .alias("covers_spread"))
            .sort(pl.col("q_train").fill_nan(2.0).fill_null(2.0), "p_train"))


def _passes(t: pl.DataFrame) -> int:
    return int(t["verdict"].is_in(["confirmed", "holds direction", "fails holdout"]).sum())


def top_slots(tests: pl.DataFrame, n: int = 15, *, family: str | None = None, weekday: str | None = None,
              verdicts: tuple[str, ...] = ("confirmed", "holds direction")) -> pl.DataFrame:
    """ The most consistent slots: passing verdicts first, then most years with the same sign, then q. """
    t = tests.filter(pl.col("verdict").is_in(list(verdicts)))
    if family:
        t = t.filter(pl.col("family") == family)
    if weekday:
        t = t.filter(pl.col("weekday") == weekday)
    return (t.sort([pl.col("verdict") != "confirmed", pl.col("years_same_sign"), "q_train"],
                   descending=[False, True, False])
            .select("symbol", "family", "slot_label", "weekday", "n_train", "effect_train", "q_train",
                    "effect_test", "p_test", "years_same_sign", "net_train", "covers_spread", "verdict").head(n))


#!================================================================================(80)
#! the scan as one object
#!--------------------------------------------------------------------------------(80)
@dataclass
class ScanResult:
    cfg: ScanConfig
    frame: pl.DataFrame
    slots: pl.DataFrame
    tests: pl.DataFrame
    holdout_from: int | None
    _placebo: pl.DataFrame | None = field(default=None, repr=False)

    def placebo(self, seed: int = 1) -> pl.DataFrame:
        """ scan_tests on shuffled days (cached).

            Only the continuation rows are a real placebo: drift and box follow-through
            are properties of the slot's outcomes alone, which the shuffle keeps.
        """
        if self._placebo is None:
            self._placebo = scan_tests(shuffle_days(self.frame, seed), self.cfg)
        return self._placebo

    def summary(self) -> dict:
        t = self.tests
        tested = t.filter(pl.col("p_train").is_not_nan() & pl.col("p_train").is_not_null())
        vc = dict(t["verdict"].value_counts().iter_rows())
        out = {
            "label": self.cfg.label(),
            "rows (day x slot)": self.frame.height,
            "days per symbol": dict(self.frame.group_by("symbol").agg(pl.col("date").n_unique()).sort("symbol").iter_rows()),
            "years": f"{self.frame['year'].min()}-{self.frame['year'].max()}",
            "holdout_from": self.holdout_from,
            "slots": len(self.cfg.slot_minutes),
            "tests (with enough days)": tested.height,
            "fdr": self.cfg.fdr,
            "verdicts": vc,
        }
        if self._placebo is not None:
            out["placebo passes (continuation)"] = _passes(self._placebo.filter(pl.col("family") == "continuation"))
            out["real passes (continuation)"] = _passes(t.filter(pl.col("family") == "continuation"))
        busiest = (self.slots.filter((pl.col("weekday") == "all") & (pl.col("split") == "train"))
                   .sort("range_atr_med", descending=True).head(5))
        out["most active slots (median post range / ATR)"] = [
            f"{r['symbol']} {r['slot_label']}: {r['range_atr_med']:.2f} ATR ({r['range_med']:.0f} pips)"
            for r in busiest.iter_rows(named=True)]
        out["most consistent"] = [
            f"{r['symbol']} {r['family']} {r['slot_label']} {r['weekday']}: {r['effect_train']:+.3g} "
            f"(holdout {r['effect_test']:+.3g}, q {r['q_train']:.2g}, years {r['years_same_sign']:.0%})"
            for r in top_slots(t, 10).iter_rows(named=True)]
        return out

    def conclusions(self) -> list[str]:
        cfg, t = self.cfg, self.tests
        vc = dict(t["verdict"].value_counts().iter_rows())
        tested = int(t["p_train"].is_not_nan().sum())
        passed = sum(vc.get(k, 0) for k in ("confirmed", "holds direction", "fails holdout"))
        out = [(f"{tested} slot hypotheses had enough days; {passed} pass BH at q <= {cfg.fdr} on the training "
                f"years: {vc.get('confirmed', 0)} confirmed on the holdout, {vc.get('holds direction', 0)} same sign "
                f"but weak, {vc.get('fails holdout', 0)} reverse.")]
        if self._placebo is not None:
            fake = _passes(self._placebo.filter(pl.col("family") == "continuation"))
            real = _passes(t.filter(pl.col("family") == "continuation"))
            ratio = "well above" if real > 3 * max(fake, 1) else "not clearly above"
            out.append(f"Continuation: {real} pass on real days vs {fake} on shuffled days, so the real scan is "
                       f"{ratio} the noise floor. (Drift and box follow-through can't be shuffled away; for them "
                       f"the holdout and the years are the check.)")
        for fam in FAMILIES:
            c = t.filter((pl.col("family") == fam) & (pl.col("verdict") == "confirmed"))
            if c.height:
                cs = c.filter(pl.col("covers_spread")).height
                slots = ", ".join(sorted({f"{r['slot_label']}" for r in c.head(8).iter_rows(named=True)}))
                out.append(f"{fam}: {c.height} confirmed (symbol x weekday x slot), {cs} of them bigger than the spread; "
                           f"slots include {slots}.")
        if not vc.get("confirmed"):
            out.append("No slot survived every check. Activity still differs by time (see the profile), but "
                       "direction, continuation and box follow-through look like noise at these windows.")
        else:
            out.append("Next: run the n01 study at the best slot (section 6) to look at it in depth. Its own "
                       "q-values don't know about this search, so judge it by the holdout and the years.")
        return out

    def results(self) -> StudyResults:
        cols = ["symbol", "family", "slot_label", "weekday", "n_train", "effect_train", "q_train", "effect_test",
                "p_test", "years_same_sign", "covers_spread", "verdict"]
        tables = {"slots": self.slots, "tests": self.tests}
        if self._placebo is not None:
            tables["placebo_tests"] = self._placebo
        return StudyResults(study=STUDY, config=self.cfg.model_dump(mode="json"), config_hash=self.cfg.hash,
                            tables=tables, summary=self.summary(), brief_tables={"tests": cols})


def scan_from_bars(bars: Mapping[str, pl.DataFrame], cfg: ScanConfig) -> ScanResult:
    fr = build_slots(bars, cfg)
    if fr.is_empty():
        raise ValueError(f"no slot rows for {cfg.label()}")
    return ScanResult(cfg=cfg, frame=fr, slots=slot_table(fr, cfg), tests=scan_tests(fr, cfg),
                      holdout_from=holdout_year(fr["year"].unique().to_list(), cfg))


def run_scan(lake: Lake, cfg: ScanConfig) -> ScanResult:
    return scan_from_bars(load_scan_data(lake, cfg), cfg)
