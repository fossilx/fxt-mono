#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: cli

    pixi run research manual_studies p01_breakouts run                                   # GBPJPY @ london
    pixi run research manual_studies p01_breakouts run -s GBPJPY -s EURUSD --open london --open new_york
    pixi run research manual_studies p01_breakouts run -s GBPJPY --open "Europe/London 07:00" --years 2016-2024
    pixi run research manual_studies p01_breakouts scan -s GBPJPY -s EURJPY --tz Europe/London --step 15
    pixi run research manual_studies p01_breakouts show                                  # saved results
    pixi run research manual_studies p01_breakouts brief HASH                            # one result as markdown

Every (symbol, open) pair is its own study and its own results folder in
runs/manual_studies/p01_breakouts/data/results/<config-hash>/.
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json

import click
import polars as pl
from rich.console import Console
from rich.table import Table

from . import PROJECT
from .config import BreakoutConfig

__all__ = ["cli"]

console = Console()


def _years(spec: str | None) -> tuple[int, ...]:
    if not spec:
        return ()
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return tuple(sorted(set(out)))


def _results_dir():
    return PROJECT.paths().ensure().data.dir("results")


@click.group()
def cli():
    """ Session-open breakout event study. """


@cli.command()
@click.option("-s", "--symbol", "symbols", multiple=True, default=("GBPJPY",), show_default=True,
              help="studied pair; repeat for several (each runs as its own study)")
@click.option("-x", "--cross", "cross", multiple=True, default=("EURJPY", "USDJPY"), show_default=True,
              help="cross-pair features; repeat")
@click.option("-o", "--open", "opens", multiple=True, default=("london",), show_default=True,
              help="preset (london, new_york, tokyo, ...) or 'Area/City HH:MM'; repeat")
@click.option("--years", default=None, help="e.g. 2016-2024 or 2020,2022 (default: all)")
@click.option("--holdout-from", type=int, default=None, help="first holdout year (default: last ~30%)")
@click.option("--shuffles", default=200, show_default=True)
@click.option("--no-save", is_flag=True)
def run(symbols, cross, opens, years, holdout_from, shuffles, no_save):
    """ Run one study per (symbol, open) and save each result. """
    from fxtlake.services import get_lake

    from .study import run_study
    lake = get_lake()
    t = Table("symbol", "open", "hash", "events", "holdout", "confirmed", "holds", "fails", "model auc (holdout)")
    for sym in symbols:
        for op in opens:
            cfg = BreakoutConfig(symbols=(sym,), cross_symbols=tuple(c for c in cross if c != sym), open=op,
                                 years=_years(years), holdout_from=holdout_from, n_shuffles=shuffles)
            with console.status(f"{cfg.label()} ..."):
                st = run_study(lake, cfg)
            v = st.tests["verdict"].value_counts()
            vc = dict(v.iter_rows())
            ms = st.model.summary.filter(pl.col("split") == "test") if st.model.summary.height else st.model.summary
            auc = ", ".join(f"{r['features']} {r['auc']:.3f}" for r in ms.iter_rows(named=True)) or "—"
            if not no_save:
                st.results().save(_results_dir())
            t.add_row(sym, str(cfg.open_time), cfg.hash, str(st.frame.height), str(st.holdout_from),
                      str(vc.get("confirmed", 0)), str(vc.get("holds direction", 0)), str(vc.get("fails holdout", 0)), auc)
    console.print(t)
    if not no_save:
        console.print(f"saved in {_results_dir()}")


@cli.command()
@click.option("-s", "--symbol", "symbols", multiple=True, default=("GBPJPY",), show_default=True,
              help="pair; repeat for several (each is scanned on its own)")
@click.option("--tz", default="Europe/London", show_default=True, help="time zone of the slots")
@click.option("--step", default=15, show_default=True, help="minutes between slots")
@click.option("--pre", "pre_minutes", default=60, show_default=True)
@click.option("--post", "post_minutes", default=60, show_default=True)
@click.option("--years", default=None, help="e.g. 2016-2024 or 2020,2022 (default: all)")
@click.option("--holdout-from", type=int, default=None, help="first holdout year (default: last ~30%)")
@click.option("--no-save", is_flag=True)
def scan(symbols, tz, step, pre_minutes, post_minutes, years, holdout_from, no_save):
    """ Time-of-day scan: every slot as a candidate open (see notebook n02). """
    from fxtlake.services import get_lake

    from .scan import ScanConfig, run_scan, top_slots
    lake = get_lake()
    for sym in symbols:
        cfg = ScanConfig(symbols=(sym,), tz=tz, step=step, pre_minutes=pre_minutes, post_minutes=post_minutes,
                         years=_years(years), holdout_from=holdout_from)
        with console.status(f"{cfg.label()} ..."):
            sc = run_scan(lake, cfg)
            sc.placebo()
        for line in sc.conclusions():
            console.print(f"- {line}")
        top = top_slots(sc.tests, 10)
        if top.height:
            t = Table(*top.columns)
            for r in top.iter_rows():
                t.add_row(*[f"{v:.3g}" if isinstance(v, float) else str(v) for v in r])
            console.print(t)
        if not no_save:
            console.print(f"saved {sc.results().save(_results_dir())}")


@cli.command()
def show():
    """ Saved results, newest first. """
    root = _results_dir()
    metas = []
    for p in root.glob("*/summary.json"):
        metas.append(json.loads(p.read_text()))
    if not metas:
        console.print(f"no results in {root}")
        return
    t = Table("hash", "created", "label", "years", "events", "verdicts")
    for m in sorted(metas, key=lambda m: m["created"], reverse=True):
        s = m["summary"]
        t.add_row(m["config_hash"], m["created"], s.get("label", ""), s.get("years", ""), str(s.get("events", "")),
                  ", ".join(f"{k} {v}" for k, v in s.get("verdicts", {}).items()))
    console.print(t)


@cli.command()
@click.argument("config_hash")
def brief(config_hash):
    """ Print one saved result's brief (markdown). """
    p = _results_dir() / config_hash / "brief.md"
    if not p.exists():
        raise click.ClickException(f"no result {config_hash} in {_results_dir()}")
    click.echo(p.read_text())
