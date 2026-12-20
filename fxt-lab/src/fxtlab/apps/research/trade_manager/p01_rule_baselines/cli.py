#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p01_rule_baselines: cli

    pixi run research trade_manager p01_rule_baselines run                          # EURJPY, all years but 2024
    pixi run research trade_manager p01_rule_baselines run -s EURJPY -s USDJPY --years 2016-2023
    pixi run research trade_manager p01_rule_baselines run -s GBPJPY --channel 55 --seeds 5
    pixi run research trade_manager p01_rule_baselines run -s EURJPY --side long        # longs only (control too)
    pixi run research trade_manager p01_rule_baselines run --synthetic                  # random walk, no lake
    pixi run research trade_manager p01_rule_baselines run -s EURJPY --interval 4HOUR   # 4-hour Donchian + 4h ATR
    pixi run research trade_manager p01_rule_baselines run -s EURJPY --trend-filter with --trend-tf 1DAY
    pixi run research trade_manager p01_rule_baselines run -p breakeven_trail -s GBPJPY  # one policy (defaults)
    pixi run research trade_manager p01_rule_baselines run --source rsi_revert -s EURUSD  # another entry (defaults)
    pixi run research trade_manager p01_rule_baselines run -s GBPJPY --interval 4HOUR --hold-weekend  # gaps allowed
    pixi run research trade_manager p01_rule_baselines show                         # saved results
    pixi run research trade_manager p01_rule_baselines brief HASH                   # one result as markdown

All symbols given to one `run` are one study (pooled tables, plus per-symbol
tables). Results go to runs/trade_manager/p01_rule_baselines/results/<hash>/.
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
from .config import BaselineConfig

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
    return results_dir(PROJECT)


@click.group()
def cli():
    """ Rule policies on Donchian proposals vs random proposals. """


@cli.command()
@click.option("-s", "--symbol", "symbols", multiple=True, default=("EURJPY",), show_default=True,
              help="pair; repeat for several (one pooled study)")
@click.option("--years", default=None, help="e.g. 2016-2023 or 2020,2022 (default: all but the lockbox year)")
@click.option("--source", "source_kind", type=click.Choice(["donchian", "ma_cross", "rsi_revert"]), default="donchian",
              show_default=True, help="the entry (its own parameters at their defaults, except --channel for donchian)")
@click.option("--channel", default=20, show_default=True, help="Donchian channel, in bars")
@click.option("--stop-atr", default=2.0, show_default=True, help="initial stop, in ATRs")
@click.option("--fade", is_flag=True, help="trade against the breakout")
@click.option("--seeds", default=3, show_default=True, help="random-proposal controls per symbol")
@click.option("--side", type=click.Choice(["both", "long", "short"]), default="both", show_default=True,
              help="restrict real and random proposals to one side")
@click.option("--synthetic", is_flag=True, help="random-walk bars instead of the lake (a separate config hash)")
@click.option("--interval", type=click.Choice(["1HOUR", "4HOUR"]), default="1HOUR", show_default=True,
              help="Donchian bars; 4HOUR also sets the broker's ATR to 4-hour bars")
@click.option("--trend-filter", type=click.Choice(["none", "with", "against"]), default="none", show_default=True,
              help="keep only breakouts with / against the trend state on --trend-tf")
@click.option("--trend-tf", type=click.Choice(["1HOUR", "4HOUR", "1DAY"]), default="1DAY", show_default=True)
@click.option("-p", "--policy", "policies", multiple=True,
              help="policy kind with its default parameters (fixed, trail_only, breakeven_trail, partial_trail, "
                   "time_decay); repeat for several; default: the seven default policies")
@click.option("--hold-weekend", is_flag=True,
              help="keep positions over the weekend (stops gapped at Sunday's open fill there); default: flat by Friday")
@click.option("--max-hold", type=int, default=None,
              help="force-close after this many decision periods (default 120, or 600 with --hold-weekend)")
@click.option("--no-save", is_flag=True)
def run(symbols, years, source_kind, channel, stop_atr, fade, seeds, side, synthetic, interval, trend_filter, trend_tf,
        policies, hold_weekend, max_hold, no_save):
    """ Run the study and save it. """
    from fxtlab.manager.broker import BrokerConfig
    from fxtlab.manager.sources import BAR_SOURCES
    from fxtlake.services import get_lake

    from .study import run_study

    cfg = BaselineConfig(symbols=symbols, years=_years(years), random_seeds=seeds, sides=side,
                         policies=tuple({"kind": k} for k in policies),
                         data="synthetic" if synthetic else "lake",
                         source=BAR_SOURCES[source_kind](
                             stop_atr=stop_atr, side_rule="fade" if fade else "follow", interval=interval,
                             trend_filter=trend_filter, trend_tf=trend_tf,
                             **({"channel": channel} if source_kind == "donchian" else {})),
                         broker=BrokerConfig(atr_hours=4 if interval == "4HOUR" else 1, flat_on_weekend=not hold_weekend,
                                             max_hold_bars=max_hold or (600 if hold_weekend else 120)))
    with console.status(cfg.label()) as status:
        res = run_study(None if synthetic else get_lake(), cfg, progress=lambda m: status.update(f"{cfg.label()}: {m}"))
    s = res.summary()
    t = Table(*["kind", "policy", "trades", "net_r", "t_naive", "hit_rate", "payoff", "cost_bp", "hours_held"])
    for r in s.iter_rows(named=True):
        t.add_row(r["kind"], r["policy"], str(r["trades"]), f"{r['net_r']:+.3f}", f"{r['t_naive']:+.2f}",
                  f"{r['hit_rate']:.0%}", f"{r['payoff']:.2f}", f"{r['cost_bp']:.2f}", f"{r['hours_held']:.1f}")
    console.print(t)
    for line in res.conclusions():
        console.print(f"- {line}")
    if not no_save:
        console.print(f"saved in {res.save(_results_dir())}")


@cli.command()
def show():
    """ Saved results, newest first. """
    root = _results_dir()
    metas = [json.loads(p.read_text()) for p in root.glob("*/summary.json")]
    if not metas:
        console.print(f"no results in {root}")
        return
    t = Table("hash", "created", "label", "years", "proposals")
    for m in sorted(metas, key=lambda m: m["created"], reverse=True):
        yrs = m["years"]
        t.add_row(m["hash"], m["created"], m["label"], f"{yrs[0]}-{yrs[-1]}" if yrs else "", str(m["proposals_real"]))
    console.print(t)


@cli.command()
@click.argument("hash_")
def brief(hash_):
    """ One saved result as markdown. """
    p = _results_dir() / hash_ / "brief.md"
    if not p.exists():
        raise click.ClickException(f"no result {hash_} in {_results_dir()}")
    click.echo(p.read_text())
