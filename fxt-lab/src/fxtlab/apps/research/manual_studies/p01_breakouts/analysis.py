#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: analyses

Everything here takes the event frame (events.build_events) and the config.

    fr = prepare(frame, cfg)            adds split (train/test), dir_{w}, str_{w} (buckets fitted on train)
    conditional_table(fr, cfg)          P(up at h | pre dir, strength) with Wilson CIs, per split
    transition(fr, w, h)                sign(pre) x sign(fwd) counts and row probabilities
    persistence_table(fr, cfg)          Spearman(pre ret_w, fwd_h) and leg-to-leg correlations
    hit_table(fr, cfg)                  P(+-X pips touched within n min), also with/against the pre direction
    box_table(fr, cfg)                  box break rates, timing and follow-through net of spread
    strategy_table(fr, cfg)             follow the pre direction from t0 to t0 + h: gross / net pips
    by_year(fr, ...)                    any of the strategies per year
    model_walk_forward(fr, cfg)         logistic model of sign(fwd_{model_horizon}): own vs own + cross features
    run_tests(fr, cfg)                  every hypothesis above, one table: train p, BH q, holdout, years

Every test has the same shape: an effect measured on the training years, a
p-value from a shuffled-date baseline (outcomes permuted across days), a BH
q-value across the whole family of tests, then the same effect on the
holdout years and per year. `verdict` reads those four together.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math
from collections.abc import Callable
from itertools import pairwise
from dataclasses import dataclass

import numpy as np
import polars as pl

from ..common.stats import (
    TestResult, agreement_test, auc, bh_adjust, corr_test, fit_logistic, mean_test, predict_logistic, spearman, wilson,
)
from .config import BreakoutConfig

__all__ = [
    "holdout_year", "prepare", "conditional_table", "transition", "persistence_table", "hit_table",
    "box_table", "strategy_table", "by_year", "model_walk_forward", "ModelResult", "run_tests",
    "pair_consistency", "VERDICTS",
]

VERDICTS = ("confirmed", "holds direction", "fails holdout", "not significant", "too few")


#!================================================================================(80)
#! split + buckets
#!--------------------------------------------------------------------------------(80)
def holdout_year(years: list[int], cfg: BreakoutConfig) -> int | None:
    """ First holdout year: cfg.holdout_from, else the last ~30% of years (None with one year). """
    years = sorted(set(years))
    if cfg.holdout_from is not None:
        return cfg.holdout_from
    if len(years) < 2:
        return None
    return years[-max(1, round(0.3 * len(years)))]


def prepare(frame: pl.DataFrame, cfg: BreakoutConfig) -> pl.DataFrame:
    """ Adds `split`, `dir_{w}` (+1/-1/0) and `str_{w}` (1 = weakest .. str_bins) for each pre window.

        Strength buckets are quantiles of |ret_{w}| on the training rows only.
    """
    hy = holdout_year(frame["year"].unique().to_list(), cfg)
    fr = frame.with_columns(
        pl.when(pl.lit(hy is not None) & (pl.col("year") >= (hy or 0))).then(pl.lit("test"))
        .otherwise(pl.lit("train")).alias("split"))
    train = fr.filter(pl.col("split") == "train")
    for w in cfg.pre_windows:
        a = train[f"ret_{w}"].abs().drop_nulls().to_numpy()
        edges = np.quantile(a, np.linspace(0, 1, cfg.str_bins + 1)[1:-1]) if len(a) else np.array([])
        fr = fr.with_columns(
            pl.col(f"ret_{w}").sign().cast(pl.Int8).alias(f"dir_{w}"),
            pl.col(f"ret_{w}").abs().map_batches(
                lambda s, e=edges: pl.Series(np.searchsorted(e, s.to_numpy(), "right") + 1, dtype=pl.Int8),
                return_dtype=pl.Int8).alias(f"str_{w}"),
        )
    return fr


def _symbols(fr: pl.DataFrame) -> list[str]:
    return fr["symbol"].unique(maintain_order=True).to_list()


#!================================================================================(80)
#! descriptive tables
#!--------------------------------------------------------------------------------(80)
def _rate_row(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"n": n, "k": k, "p": k / n if n else math.nan, "lo": lo, "hi": hi}


def conditional_table(fr: pl.DataFrame, cfg: BreakoutConfig) -> pl.DataFrame:
    """ P(fwd_h > 0) by symbol, split, pre window, pre direction and strength bucket (0 = all buckets).

        `p_cont` is the continuation rate, P(sign(fwd_h) == pre direction).
    """
    rows = []
    for (sym, split), g in fr.group_by("symbol", "split", maintain_order=True):
        for w in cfg.pre_windows:
            for d in (1, -1):
                for b in [0, *range(1, cfg.str_bins + 1)]:
                    m = g.filter((pl.col(f"dir_{w}") == d) & ((pl.col(f"str_{w}") == b) if b else pl.lit(True)))
                    for h in cfg.horizons:
                        y = m[f"fwd_{h}_pips"].drop_nulls().to_numpy()
                        y = y[y != 0]
                        k = int((y > 0).sum())
                        r = _rate_row(k, len(y))
                        rows.append({"symbol": sym, "split": split, "w": w, "dir": d, "str": b, "h": h, **r,
                                     "p_cont": (r["p"] if d > 0 else 1 - r["p"]) if r["n"] else math.nan})
    return pl.DataFrame(rows)


def transition(fr: pl.DataFrame, w: int, h: int, *, split: str | None = "train") -> pl.DataFrame:
    """ Counts of sign(ret_w) -> sign(fwd_h) (rows: pre, cols: post), with row shares. """
    g = fr if split is None else fr.filter(pl.col("split") == split)
    t = (g.select(pl.col(f"ret_{w}").sign().cast(pl.Int8).alias("pre"),
                  pl.col(f"fwd_{h}_pips").sign().cast(pl.Int8).alias("post"))
         .drop_nulls().group_by("pre", "post").len()
         .pivot(on="post", index="pre", values="len").fill_null(0).sort("pre", descending=True))
    for c in ("-1", "0", "1"):
        if c not in t.columns:
            t = t.with_columns(pl.lit(0, dtype=pl.UInt32).alias(c))
    tot = pl.col("-1") + pl.col("0") + pl.col("1")
    return t.select("pre", pl.col("1").alias("post_up"), pl.col("-1").alias("post_down"), pl.col("0").alias("post_flat"),
                    (pl.col("1") / tot).alias("share_up"), (pl.col("-1") / tot).alias("share_down"))


def persistence_table(fr: pl.DataFrame, cfg: BreakoutConfig) -> pl.DataFrame:
    """ Spearman correlations: pre ret_w vs fwd_h ("pre"), and fwd_a vs fwd_b - fwd_a ("leg"). """
    rows = []
    for (sym, split), g in fr.group_by("symbol", "split", maintain_order=True):
        for w in cfg.pre_windows:
            for h in cfg.horizons:
                x, y = g[f"ret_{w}"].to_numpy(), g[f"fwd_{h}_pips"].to_numpy()
                ok = np.isfinite(x) & np.isfinite(y)
                rows.append({"symbol": sym, "split": split, "kind": "pre", "a": -w, "b": h, "n": int(ok.sum()),
                             "rho": spearman(x[ok], y[ok]) if ok.sum() > 10 else math.nan})
        hs = list(cfg.horizons)
        for a, b in pairwise(hs):
            x = g[f"fwd_{a}_pips"].to_numpy()
            y = g[f"fwd_{b}_pips"].to_numpy() - x
            ok = np.isfinite(x) & np.isfinite(y)
            rows.append({"symbol": sym, "split": split, "kind": "leg", "a": a, "b": b, "n": int(ok.sum()),
                         "rho": spearman(x[ok], y[ok]) if ok.sum() > 10 else math.nan})
    return pl.DataFrame(rows)


def hit_table(fr: pl.DataFrame, cfg: BreakoutConfig, *, w: int | None = None) -> pl.DataFrame:
    """ P(+X touched within n minutes), P(-X), P(either), and P(X touched in the pre direction) for window w. """
    w = w or cfg.pre_windows[len(cfg.pre_windows) // 2]
    rows = []
    for (sym, split), g in fr.group_by("symbol", "split", maintain_order=True):
        d = g[f"dir_{w}"].to_numpy()
        for x in cfg.hit_pips:
            up = g[f"up_{x:g}_min"].fill_null(np.inf).to_numpy()
            dn = g[f"dn_{x:g}_min"].fill_null(np.inf).to_numpy()
            with_ = np.where(d > 0, up, np.where(d < 0, dn, np.inf))
            against = np.where(d > 0, dn, np.where(d < 0, up, np.inf))
            for n in cfg.horizons:
                N, Nd = len(up), int((d != 0).sum())
                for what, arr, tot in (("up", up, N), ("down", dn, N), ("either", np.minimum(up, dn), N),
                                       ("with pre", with_, Nd), ("against pre", against, Nd)):
                    rows.append({"symbol": sym, "split": split, "x_pips": x, "within": n, "what": what,
                                 **_rate_row(int((arr <= n).sum()), tot)})
    return pl.DataFrame(rows)


def box_table(fr: pl.DataFrame, cfg: BreakoutConfig) -> pl.DataFrame:
    """ Per symbol and split: break rate, side, timing, follow-through (gross and net of spread), by box size. """
    rows = []
    _frac = pl.col("box_atr").rank("ordinal") / pl.col("box_atr").count()  # terciles of box size, all years
    fr = fr.with_columns(pl.when(_frac <= 1 / 3).then(pl.lit("small")).when(_frac <= 2 / 3).then(pl.lit("mid"))
                         .otherwise(pl.lit("large")).alias("box_size"))
    for (sym, split), g in fr.group_by("symbol", "split", maintain_order=True):
        for size in ("all", "small", "mid", "large"):
            m = g if size == "all" else g.filter(pl.col("box_size") == size)
            if m.is_empty():
                continue
            b = m.filter(pl.col("brk_side") != 0)
            net = (b["brk_follow_pips"] - b["spread_pips"]).to_numpy()
            r = _rate_row(b.height, m.height)
            rows.append({
                "symbol": sym, "split": split, "box_size": size, "n_days": m.height, "p_break": r["p"],
                "p_break_lo": r["lo"], "p_break_hi": r["hi"],
                "p_up_first": (b["brk_side"] > 0).mean() if b.height else math.nan,
                "median_box_pips": m["box_pips"].median(), "median_brk_min": b["brk_min"].median(),
                "p_follow": (b["brk_follow_pips"] > 0).mean() if b.height else math.nan,
                "mean_follow_pips": b["brk_follow_pips"].mean(), "mean_net_pips": float(net.mean()) if len(net) else math.nan,
                "median_mfe_pips": b["brk_mfe_pips"].median(), "median_mae_pips": b["brk_mae_pips"].median(),
            })
    return pl.DataFrame(rows)


def _strategy_pnl(g: pl.DataFrame, w: int, h: int, b: int, side: int = 1) -> pl.DataFrame:
    m = g.filter((pl.col(f"dir_{w}") != 0) & ((pl.col(f"str_{w}") == b) if b else pl.lit(True)))
    gross = side * pl.col(f"dir_{w}") * pl.col(f"fwd_{h}_pips")
    return m.select("symbol", "year", "split", gross.alias("gross"), (gross - pl.col("spread_pips")).alias("net"))


def strategy_table(fr: pl.DataFrame, cfg: BreakoutConfig) -> pl.DataFrame:
    """ Enter at t0 in the pre-window direction (side=+1, "follow") and exit at t0 + h. Net = gross - spread.

        A negative mean on "follow" is a positive "fade" before costs, but the
        fade pays the spread too: compare |mean gross| with the spread.
    """
    rows = []
    for (sym, split), g in fr.group_by("symbol", "split", maintain_order=True):
        for w in cfg.pre_windows:
            for b in [0, *range(1, cfg.str_bins + 1)]:
                for h in cfg.horizons:
                    p = _strategy_pnl(g, w, h, b)
                    gross = p["gross"].drop_nulls().to_numpy()
                    if not len(gross):
                        continue
                    rows.append({"symbol": sym, "split": split, "w": w, "str": b, "h": h, "n": len(gross),
                                 "mean_gross": float(gross.mean()), "mean_spread": float(g["spread_pips"].mean()),
                                 "mean_net": float(p["net"].drop_nulls().mean()),
                                 "hit": float((gross > 0).mean()),
                                 "t": float(gross.mean() / (gross.std(ddof=1) / math.sqrt(len(gross))))
                                 if len(gross) > 2 and gross.std() > 0 else math.nan})
    return pl.DataFrame(rows)


def by_year(fr: pl.DataFrame, w: int, h: int, b: int = 0, side: int = 1) -> pl.DataFrame:
    """ The follow strategy (or fade with side=-1) per symbol and year. """
    p = _strategy_pnl(fr, w, h, b, side)
    return (p.group_by("symbol", "year", "split").agg(
        pl.len().alias("n"), pl.col("gross").mean().alias("mean_gross"), pl.col("net").mean().alias("mean_net"),
        (pl.col("gross") > 0).mean().alias("hit"), pl.col("net").sum().alias("total_net"))
        .sort("symbol", "year"))


#!================================================================================(80)
#! cross-pair model
#!--------------------------------------------------------------------------------(80)
def model_features(fr: pl.DataFrame, cfg: BreakoutConfig) -> tuple[list[str], list[str]]:
    own = [f"{k}_{w}" for w in cfg.pre_windows for k in ("ret", "range", "rv", "pos")] + ["box_atr"]
    cross = [c for c in fr.columns if c.startswith("x_")]
    return own, cross


def _fit_predict(Xtr, ytr, Xte):
    mu, sd = np.nanmean(Xtr, 0), np.nanstd(Xtr, 0)
    sd[~np.isfinite(sd) | (sd == 0)] = 1.0
    mu[~np.isfinite(mu)] = 0.0
    ztr, zte = np.nan_to_num((Xtr - mu) / sd), np.nan_to_num((Xte - mu) / sd)
    w = fit_logistic(ztr, ytr, l2=float(len(ytr)) * 0.01)
    return predict_logistic(w, zte), w


@dataclass
class ModelResult:
    #: per symbol, feature set and year: n, auc, acc, base rate
    folds: pl.DataFrame
    #: per symbol and feature set: walk-forward AUC on train-split years and holdout years, shuffled-label null
    summary: pl.DataFrame
    #: standardized coefficients fitted on all training rows (own + cross)
    coefs: pl.DataFrame


def model_walk_forward(fr: pl.DataFrame, cfg: BreakoutConfig, *, min_train_years: int = 2,
                       n_shuffles: int = 20) -> ModelResult:
    """ Expanding-window walk-forward by year: fit on years < Y, score year Y.

        Target: fwd_{model_horizon} > 0. Feature sets: own pre-window only, and
        own + cross-pair. The null is the same procedure with training labels
        shuffled, `n_shuffles` times.
    """
    h = cfg.model_horizon
    own, cross = model_features(fr, cfg)
    sets = {"own": own, "own+cross": own + cross} if cross else {"own": own}
    rng = np.random.default_rng(cfg.seed)
    fold_rows, sum_rows, coef_rows = [], [], []
    for sym in _symbols(fr):
        g = fr.filter((pl.col("symbol") == sym) & pl.col(f"fwd_{h}_pips").is_not_null()
                      & (pl.col(f"fwd_{h}_pips") != 0))
        years = sorted(g["year"].unique().to_list())
        y_all = (g[f"fwd_{h}_pips"].to_numpy() > 0).astype(float)
        yr = g["year"].to_numpy()
        split = g["split"].to_numpy()
        for name, cols in sets.items():
            X = g.select(cols).to_numpy().astype(float)
            preds = np.full(len(y_all), np.nan)
            null_preds = np.full((n_shuffles, len(y_all)), np.nan)
            for Y in years[min_train_years:]:
                tr, te = yr < Y, yr == Y
                if tr.sum() < 50 or te.sum() < 10:
                    continue
                preds[te], _ = _fit_predict(X[tr], y_all[tr], X[te])
                for s in range(n_shuffles):
                    null_preds[s, te], _ = _fit_predict(X[tr], rng.permutation(y_all[tr]), X[te])
                a = auc(y_all[te], preds[te])
                fold_rows.append({"symbol": sym, "features": name, "year": int(Y), "split": split[te][0],
                                  "n": int(te.sum()), "auc": a, "acc": float(((preds[te] > 0.5) == y_all[te]).mean()),
                                  "base_up": float(y_all[te].mean())})
            for part in ("train", "test"):
                m = np.isfinite(preds) & (split == part)
                if m.sum() < 20:
                    continue
                obs = auc(y_all[m], preds[m])
                null = np.array([auc(y_all[m], null_preds[s, m]) for s in range(n_shuffles)])
                p = float((1 + (np.abs(null - 0.5) >= abs(obs - 0.5)).sum()) / (1 + n_shuffles))
                sum_rows.append({"symbol": sym, "features": name, "split": part, "n": int(m.sum()), "auc": obs,
                                 "null_mean": float(null.mean()), "null_p95": float(np.quantile(null, 0.95)), "p": p})
        tr = split == "train"
        cols = sets["own+cross" if cross else "own"]
        if tr.sum() >= 50:
            X = g.select(cols).to_numpy().astype(float)
            _, w = _fit_predict(X[tr], y_all[tr], X[tr][:1])
            coef_rows += [{"symbol": sym, "feature": c, "coef": float(v)} for c, v in zip(cols, w[1:])]
    return ModelResult(pl.DataFrame(fold_rows), pl.DataFrame(sum_rows), pl.DataFrame(coef_rows))


#!================================================================================(80)
#! the tests table
#!--------------------------------------------------------------------------------(80)
@dataclass
class _Spec:
    family: str
    label: str
    kind: str                     # "agree" | "corr" | "mean"
    #: rows -> (signal, outcome); for "mean", signal is ignored
    pick: Callable[[pl.DataFrame], tuple[np.ndarray, np.ndarray]]
    meta: dict


def _effect(kind: str, s: np.ndarray, o: np.ndarray) -> tuple[float, int]:
    """ The effect without shuffles (used per year): agreement above independence, rho, or mean. """
    if kind == "mean":
        o = o[np.isfinite(o)]
        return (float(o.mean()) if len(o) >= 5 else math.nan), len(o)
    ok = np.isfinite(s) & np.isfinite(o)
    s, o = s[ok], o[ok]
    if kind == "agree":
        s, o = np.sign(s), np.sign(o)
        ok = (s != 0) & (o != 0)
        s, o = s[ok], o[ok]
        if len(s) < 5:
            return math.nan, len(s)
        ps, po = (s > 0).mean(), (o > 0).mean()
        return float((s == o).mean() - (ps * po + (1 - ps) * (1 - po))), len(s)
    return (spearman(s, o) if len(s) >= 5 else math.nan), len(s)


def _run(spec: _Spec, g: pl.DataFrame, cfg: BreakoutConfig, rng: np.random.Generator) -> TestResult:
    s, o = spec.pick(g)
    if spec.kind == "agree":
        return agreement_test(s, o, n_shuffles=cfg.n_shuffles, rng=rng)
    if spec.kind == "corr":
        return corr_test(s, o, n_shuffles=cfg.n_shuffles, rng=rng)
    return mean_test(o)


def _specs(cfg: BreakoutConfig) -> list[_Spec]:
    out: list[_Spec] = []
    wmid = cfg.pre_windows[len(cfg.pre_windows) // 2]
    for w in cfg.pre_windows:
        for b in [0, *range(1, cfg.str_bins + 1)]:
            sel = (lambda g, w=w, b=b: g.filter(pl.col(f"str_{w}") == b)) if b else (lambda g: g)
            for h in cfg.horizons:
                out.append(_Spec(
                    "continuation", f"P(fwd{h} same sign as pre{w}), str={b or 'all'}", "agree",
                    lambda g, w=w, h=h, sel=sel: (sel(g)[f"dir_{w}"].to_numpy().astype(float),
                                                  sel(g)[f"fwd_{h}_pips"].to_numpy()),
                    {"w": w, "h": h, "str": b}))
        for h in cfg.horizons:
            out.append(_Spec("persistence", f"rho(pre{w} ret, fwd{h})", "corr",
                             lambda g, w=w, h=h: (g[f"ret_{w}"].to_numpy(), g[f"fwd_{h}_pips"].to_numpy()),
                             {"w": w, "h": h}))
    hs = list(cfg.horizons)
    for a, b in pairwise(hs):
        out.append(_Spec("persistence", f"rho(fwd{a}, fwd{a}->{b})", "corr",
                         lambda g, a=a, b=b: (g[f"fwd_{a}_pips"].to_numpy(),
                                              g[f"fwd_{b}_pips"].to_numpy() - g[f"fwd_{a}_pips"].to_numpy()),
                         {"h": b, "a": a, "pre": False}))
    for x in cfg.hit_pips:
        out.append(_Spec("first_hit", f"P(first {x:g}-pip touch in pre{wmid} direction)", "agree",
                         lambda g, x=x: (g[f"dir_{wmid}"].to_numpy().astype(float),
                                         g[f"first_{x:g}"].to_numpy().astype(float)),
                         {"w": wmid, "x": x}))
    # not tested: "the box breaks in the pre direction" is mostly mechanical (t0 sits near the box
    # edge the pre-window moved toward, see pos_{w}); box_table shows it descriptively
    # outcome-only: no pre-window input, so the shuffled-date placebo can't null it (pre=False)
    out.append(_Spec("box_break", "mean gross pips: enter on box break, exit at t0+H", "mean",
                     lambda g: (np.array([]), g["brk_follow_pips"].to_numpy()), {"pnl": True, "pre": False}))
    for w in cfg.pre_windows:
        out.append(_Spec("box_break", f"rho(break agrees with pre{w}, pips after the break)", "corr",
                         lambda g, w=w: ((g["brk_side"] * g[f"dir_{w}"]).cast(pl.Float64)
                                         .replace(0.0, None).to_numpy(), g["brk_follow_pips"].to_numpy()),
                         {"w": w}))
    for w in cfg.pre_windows:
        for b in (0, cfg.str_bins):
            sel = (lambda g, w=w, b=b: g.filter(pl.col(f"str_{w}") == b)) if b else (lambda g: g)
            h = cfg.model_horizon
            out.append(_Spec(
                "follow", f"mean gross pips: follow pre{w} at t0, exit t0+{h}, str={b or 'all'}", "mean",
                lambda g, w=w, h=h, sel=sel: (np.array([]), (sel(g)[f"dir_{w}"] * sel(g)[f"fwd_{h}_pips"])
                                              .filter(sel(g)[f"dir_{w}"] != 0).to_numpy()),
                {"w": w, "h": h, "str": b, "pnl": True}))
    return out


def _verdict(q: float, eff_tr: float, eff_te: float, p_te: float, n_te: int, fdr: float) -> str:
    if not np.isfinite(q):
        return "too few"
    if q > fdr:
        return "not significant"
    if not np.isfinite(eff_te) or n_te == 0:
        return "holds direction"  # no holdout to check against: say so in the notes
    if np.sign(eff_te) != np.sign(eff_tr):
        return "fails holdout"
    return "confirmed" if p_te < 0.10 else "holds direction"


def run_tests(fr: pl.DataFrame, cfg: BreakoutConfig) -> pl.DataFrame:
    """ One row per (symbol, hypothesis). q is BH over every row's training p-value. """
    rng = np.random.default_rng(cfg.seed)
    specs = _specs(cfg)
    rows = []
    for sym in _symbols(fr):
        g = fr.filter(pl.col("symbol") == sym)
        tr, te = g.filter(pl.col("split") == "train"), g.filter(pl.col("split") == "test")
        years = sorted(tr["year"].unique().to_list())
        spread_tr = float(tr["spread_pips"].mean()) if tr.height else math.nan
        spread_te = float(te["spread_pips"].mean()) if te.height else math.nan
        for spec in specs:
            r_tr = _run(spec, tr, cfg, rng)
            r_te = _run(spec, te, cfg, rng) if te.height else TestResult(0, math.nan, math.nan, math.nan, math.nan)
            yearly = [_effect(spec.kind, *spec.pick(tr.filter(pl.col("year") == y)))[0] for y in years]
            yearly = [e for e in yearly if np.isfinite(e)]
            same_years = (float(np.mean([np.sign(e) == np.sign(r_tr.effect) for e in yearly]))
                          if yearly and np.isfinite(r_tr.effect) else math.nan)
            rows.append({
                "family": spec.family, "symbol": sym, "label": spec.label, "kind": spec.kind,
                "w": spec.meta.get("w"), "h": spec.meta.get("h"), "str": spec.meta.get("str"),
                "x": spec.meta.get("x"), "uses_pre": spec.meta.get("pre", True),
                "n_train": r_tr.n, "stat_train": r_tr.stat, "base_train": r_tr.base, "effect_train": r_tr.effect,
                "lo_train": r_tr.lo, "hi_train": r_tr.hi, "p_train": r_tr.p,
                "n_test": r_te.n, "stat_test": r_te.stat, "effect_test": r_te.effect, "p_test": r_te.p,
                "years_same_sign": same_years, "n_years": len(yearly),
                # trading tests: what is left of |gross| after paying the spread once (follow or fade)
                "net_train": (abs(r_tr.effect) - spread_tr) if spec.meta.get("pnl") else None,
                "net_test": (abs(r_te.effect) - spread_te) if spec.meta.get("pnl") and r_te.n else None,
            })
    t = pl.DataFrame(rows, infer_schema_length=None)
    if t.is_empty():
        return t
    q = bh_adjust(t["p_train"].to_numpy())
    t = t.with_columns(pl.Series("q_train", q))
    verdicts = [_verdict(r["q_train"], r["effect_train"], r["effect_test"], r["p_test"], r["n_test"], cfg.fdr)
                for r in t.iter_rows(named=True)]
    return (t.with_columns(pl.Series("verdict", verdicts),
                           pl.when(pl.col("net_train").is_null()).then(None)
                           .otherwise((pl.col("net_train") > 0) & (pl.col("net_test").fill_null(1.0) > 0))
                           .alias("covers_spread"))
            .sort(pl.col("q_train").fill_nan(2.0).fill_null(2.0), "p_train"))


def pair_consistency(tests: pl.DataFrame) -> pl.DataFrame:
    """ For each hypothesis, how many symbols agree on the sign of the training effect. """
    if tests.is_empty() or tests["symbol"].n_unique() < 2:
        return pl.DataFrame()
    return (tests.group_by("family", "label").agg(
        pl.len().alias("n_symbols"), (pl.col("effect_train") > 0).mean().alias("share_positive"),
        pl.col("q_train").min().alias("best_q"), pl.col("effect_train").mean().alias("mean_effect"),
        (pl.col("verdict") == "confirmed").sum().alias("n_confirmed"))
        .sort("n_confirmed", "best_q", descending=[True, False]))
