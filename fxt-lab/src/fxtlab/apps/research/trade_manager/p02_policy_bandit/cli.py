#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p02_policy_bandit: cli

    pixi run research trade_manager p02_policy_bandit run                       # newest p01 lake result, gbm
    pixi run research trade_manager p02_policy_bandit run --from 86135489dd3e --model ridge
    pixi run research trade_manager p02_policy_bandit run --margin 0.05         # decline below +0.05 R predicted
    pixi run research trade_manager p02_policy_bandit show
    pixi run research trade_manager p02_policy_bandit brief HASH

Needs a saved p01 result (`pixi run research trade_manager p01_rule_baselines run`).
Results go to runs/trade_manager/p02_policy_bandit/results/<hash>/.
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
from .config import BanditConfig

__all__ = ["cli"]

console = Console()


@click.group()
def cli():
    """ Contextual bandit: pick a management policy (or decline) from entry features. """


@cli.command()
@click.option("--from", "baseline", default=None, help="p01 result hash (default: newest built from the lake)")
@click.option("--model", type=click.Choice(["gbm", "ridge"]), default="gbm", show_default=True)
@click.option("--margin", default=0.0, show_default=True, help="decline when the predicted net R is below this")
@click.option("--no-save", is_flag=True)
def run(baseline, model, margin, no_save):
    """ Walk-forward bandit test on a saved p01 result. """
    from fxtlake.services import get_lake

    from .study import build_dataset, latest_baseline, load_baseline, run_bandit

    baseline = baseline or latest_baseline()
    base = load_baseline(baseline)
    cfg = BanditConfig(baseline=baseline, model=model, margin_r=margin)
    with console.status(f"{cfg.label()}: features"):
        ds = build_dataset(base, get_lake() if base.cfg.data == "lake" else None)
    with console.status(f"{cfg.label()}: walk-forward"):
        res = run_bandit(ds, cfg)
    s = res.summary()
    cols = ["kind", "variant", "accept_rate", "net_r", "t_clu", "diff_vs_best_fixed", "t_diff", "gap", "t_gap",
            "years_better"]
    t = Table(*cols)
    for r in s.iter_rows(named=True):
        t.add_row(*(f"{r[c]:+.3f}" if isinstance(r[c], float) else str(r[c]) for c in cols))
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
