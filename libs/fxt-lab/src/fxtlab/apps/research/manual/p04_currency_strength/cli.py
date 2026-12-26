#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p04_currency_strength: cli

    pixi run research manual p04_currency_strength build                         # 1HOUR, every year in the lake
    pixi run research manual p04_currency_strength build --interval 1MIN --years 2023-2024
    pixi run research manual p04_currency_strength build --basket all --overwrite
    pixi run research manual p04_currency_strength show [--interval 1HOUR]
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import click
from rich.console import Console
from rich.table import Table

from fxtlab.apps.research.manual.common import GROUP
from fxtlab.apps.research.manual.common.strength import (
    StrengthConfig, available_pairs, build, built_years, load_strength,
)

__all__ = ["cli"]

console = Console()


def _years(spec: str | None, lake, cfg: StrengthConfig) -> list[int]:
    if spec:
        out: list[int] = []
        for part in spec.split(","):
            a, _, b = part.partition("-")
            out += list(range(int(a), int(b or a) + 1))
        return sorted(set(out))
    return sorted({k.year for k, _p in lake.derived.scan(source="dukascopy", market="forex", interval=cfg.interval)
                   if k.symbol in available_pairs(lake, cfg)})


def _out():
    return GROUP.common().ensure().partitioned("strength")


#!================================================================================(80)
#! cli
#!--------------------------------------------------------------------------------(80)
@click.group()
def cli():
    """ Currency strength indices from every major pair. """


@cli.command("build")
@click.option("--interval", default="1HOUR", show_default=True, help="bar interval of the pairs (lake name)")
@click.option("--years", default=None, help="e.g. 2013-2024 or 2020,2022 (default: every year in the lake)")
@click.option("--basket", type=click.Choice(["others", "all"]), default="others", show_default=True)
@click.option("--min-pairs", default=5, show_default=True, help="pairs a currency needs on a bar")
@click.option("--max-fill", default=3, show_default=True, help="bars a missing pair's close is carried forward")
@click.option("--overwrite", is_flag=True, help="rebuild years that already exist")
def build_cmd(interval, years, basket, min_pairs, max_fill, overwrite):
    """ Build (missing) yearly strength files for one config. """
    from fxtlake.services import get_lake
    lake = get_lake()
    cfg = StrengthConfig(interval=interval, basket=basket, min_pairs=min_pairs, max_fill=max_fill)
    yrs = _years(years, lake, cfg)
    pairs = available_pairs(lake, cfg)
    console.print(f"config [bold]{cfg.hash}[/] · {interval} · basket={basket} · {len(pairs)} pairs · years {yrs}")
    with console.status("building..."):
        written = build(lake, _out(), cfg, yrs, overwrite=overwrite)
    console.print(f"wrote {len(written)} file(s); built years now {built_years(_out(), cfg)}")


@cli.command()
@click.option("--interval", default="1HOUR", show_default=True)
def show(interval):
    """ Stored configs for an interval, with years and a fit/coverage summary. """
    out = _out()
    found: dict[str, list[int]] = {}
    for key, _p in out.scan(interval=interval):
        found.setdefault(key.config, []).append(key.year)
    if not found:
        console.print(f"no strength files for {interval} in {out.root}")
        return
    t = Table("config", "years", "bars", "median pairs", "median fit rms bp", "p99 fit rms bp")
    for h, yrs in sorted(found.items()):
        df = load_strength(out, h, yrs, interval=interval)
        t.add_row(h, f"{min(yrs)}-{max(yrs)} ({len(yrs)})", f"{df.height:,}", f"{df['pairs'].median():.0f}",
                  f"{df['fit_rms_bp'].median():.3f}", f"{df['fit_rms_bp'].quantile(0.99):.3f}")
    console.print(t)
