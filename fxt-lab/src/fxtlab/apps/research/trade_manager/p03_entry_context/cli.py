#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p03_entry_context: cli

    pixi run research trade_manager p03_entry_context run --from 7ae4f1c9538f      # the six development pairs
    pixi run research trade_manager p03_entry_context run --from HASH --model ridge
    pixi run research trade_manager p03_entry_context show
    pixi run research trade_manager p03_entry_context brief HASH

Needs a saved p01 result containing the frozen policy (default breakeven_trail[1R,mid]).
Results go to runs/trade_manager/p03_entry_context/results/<hash>/.
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json

import click
from rich.console import Console
from rich.table import Table

from ..common import results_dir
from . import PROJECT
from .config import EntryContextConfig

__all__ = ["cli"]

console = Console()


@click.group()
def cli():
    """ Entry context (trend, support / resistance) under a frozen management policy. """


@cli.command()
@click.option("--from", "baseline", default=None, help="p01 result hash (default: newest built from the lake)")
@click.option("--policy", default="breakeven_trail[1R,mid]", show_default=True, help="the frozen p01 policy")
@click.option("--model", type=click.Choice(["gbm", "ridge"]), default="gbm", show_default=True)
@click.option("--margin", default=0.0, show_default=True, help="the filter declines proposals predicted below this")
@click.option("--no-save", is_flag=True)
def run(baseline, policy, model, margin, no_save):
    """ Hypotheses H1-H5, buckets and the walk-forward filter on a saved p01 result. """
    from fxtlake.services import get_lake

    from ..p02_policy_bandit.study import latest_baseline, load_baseline
    from .study import build_dataset, run_context

    baseline = baseline or latest_baseline()
    base = load_baseline(baseline)
    cfg = EntryContextConfig(baseline=baseline, policy=policy, model=model, margin_r=margin)
    with console.status(f"{cfg.label()}: features"):
        ds = build_dataset(base, get_lake() if base.cfg.data == "lake" else None, cfg)
    with console.status(f"{cfg.label()}: hypotheses + filter"):
        res = run_context(ds, cfg)
    t = Table("kind", "key", "hypothesis", "r_a", "r_b", "diff", "t")
    for r in res.hypotheses.iter_rows(named=True):
        f = (lambda v: "" if v is None else f"{v:+.3f}")
        t.add_row(r["kind"], r["key"], r["text"], f(r["r_a"]), f(r["r_b"]), f(r["diff"]),
                  "" if r["t"] is None else f"{r['t']:+.2f}")
    console.print(t)
    for line in res.conclusions():
        console.print(f"- {line}")
    if not no_save:
        console.print(f"saved in {res.save(results_dir(PROJECT))}")


@cli.command()
def show():
    """ Saved results, newest first. """
    root = results_dir(PROJECT)
    metas = [json.loads(p.read_text()) for p in root.glob("*/summary.json")]
    if not metas:
        console.print(f"no results in {root}")
        return
    t = Table("hash", "created", "label")
    for m in sorted(metas, key=lambda m: m["created"], reverse=True):
        t.add_row(m["hash"], m["created"], m["label"])
    console.print(t)


@cli.command()
@click.argument("hash_")
def brief(hash_):
    """ One saved result as markdown. """
    p = results_dir(PROJECT) / hash_ / "brief.md"
    if not p.exists():
        raise click.ClickException(f"no result {hash_} in {results_dir(PROJECT)}")
    click.echo(p.read_text())
