#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
examples/p01_query: cli

Query the data lake with the same selection options as `fxtlake.apps.ingest`.

    pixi run research examples p01_query query -i EURJPY -t 1HOUR -y 2024
    pixi run research examples p01_query query -i EURJPY,USDJPY -t 1MIN -y 2023-2024 -n 0
    pixi run research examples p01_query query                 # prompts for anything missing

Anything not given is auto-picked if the lake has only one choice, otherwise
prompted for (or an error with --auto). Choices are what's actually in the lake.
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import time

import click
import polars as pl
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from fxtlake.services import get_lake
from fxtlake.apps.ingest.options import ALL, YEARS, split_symbols
from fxtlab.apps.research.examples.common import banner
from fxtlab.apps.research.examples.common.lake import (
    LakeSelection, choices, describe_columns, layers_for, summary, time_col,
)

from . import PROJECT

__all__ = ["cli"]

console = Console()


#!================================================================================(80)
#! resolving the selection
#!--------------------------------------------------------------------------------(80)
def _pick_one(level: str, given: str | None, options: list, auto: bool) -> str:
    if not options:
        raise click.ClickException(f"no {level} values in the lake for this selection")
    if given is not None:
        match = [o for o in options if str(o).upper() == str(given).upper()]
        if not match:
            raise click.ClickException(f"{level} {given!r} not in the lake; available: {', '.join(map(str, options))}")
        return match[0]
    if len(options) == 1:
        console.print(f"[dim]{level}: {options[0]} (only choice)[/]")
        return options[0]
    if auto:
        raise click.ClickException(f"--{level} is required; available: {', '.join(map(str, options))}")
    return click.prompt(f"{level}", type=click.Choice([str(o) for o in options], case_sensitive=False))


def _pick_many(level: str, given: list | str | None, options: list, auto: bool) -> list:
    """ given: None, "ALL", or a list. Returns values present in the lake, in lake order. """
    if not options:
        raise click.ClickException(f"no {level} values in the lake for this selection")
    if given is None:
        if len(options) == 1:
            console.print(f"[dim]{level}: {options[0]} (only choice)[/]")
            return options
        if auto:
            raise click.ClickException(f"{level} required; available: {', '.join(map(str, options))}")
        raw = click.prompt(f"{level} (comma-separated or ALL) [{', '.join(map(str, options))}]", default=ALL)
        given = ALL if raw.strip().upper() == ALL else [p.strip() for p in raw.split(",") if p.strip()]
    if given == ALL:
        return options
    wanted = {str(g).upper() for g in given}
    picked = [o for o in options if str(o).upper() in wanted]
    missing = wanted - {str(o).upper() for o in picked}
    if missing:
        raise click.ClickException(f"{level} not in the lake: {', '.join(sorted(missing))}; available: {', '.join(map(str, options))}")
    return picked


def resolve(lake, *, layer, source, market, symbols, interval, years, auto) -> LakeSelection:
    """ Fill in the selection level by level, each from what the lake actually has. """
    sel: dict = {}
    sel["source"] = _pick_one("source", source, choices(lake, "source", layer), auto)
    sel["market"] = _pick_one("market", market, choices(lake, "market", layer, **sel), auto)
    syms = _pick_many("symbol", ALL if [s.upper() for s in symbols] == [ALL] else (symbols or None),
                      choices(lake, "symbol", layer, **sel), auto)
    sel["interval"] = _pick_one("interval", interval, choices(lake, "interval", layer, symbol=syms, **sel), auto)
    yrs = _pick_many("years", years, choices(lake, "year", layer, symbol=syms, **sel), auto)
    lt = _pick_one("layer", layer, layers_for(lake, symbol=syms, year=yrs, **sel), auto)
    return LakeSelection(layer=lt, symbols=tuple(syms), years=tuple(int(y) for y in yrs), **sel)


#!================================================================================(80)
#! output
#!--------------------------------------------------------------------------------(80)
def _df(df: pl.DataFrame, max_cols: int = 12) -> Text:
    with pl.Config(tbl_cols=max_cols, tbl_width_chars=console.width, fmt_str_lengths=30, tbl_hide_dataframe_shape=True):
        return Text(str(df))


def _describe_table(df: pl.DataFrame) -> Table:
    d = describe_columns(df)
    t = Table(title="describe (pulled rows)", title_justify="left")
    t.add_column("column", style="cyan")
    for c in d.columns[1:]:
        t.add_column(c, justify="right")
    for row in d.iter_rows():
        t.add_row(row[0], *("" if v is None else f"{v:,.6g}" for v in row[1:]))
    return t


def _summary_table(s: pl.DataFrame) -> Table:
    t = Table(title="per file", title_justify="left")
    for c in s.columns:
        t.add_column(c, justify="right" if c in ("rows", "year") else "left")
    for row in s.iter_rows(named=True):
        t.add_row(*(f"{v:,}" if c == "rows" else str(v) for c, v in row.items()))
    return t


#!================================================================================(80)
#! cli
#!--------------------------------------------------------------------------------(80)
@click.group()
def cli():
    """ Query the data lake. """


@cli.command()
@click.option("-l", "--layer", type=click.Choice(["raw", "derived"]), default=None,
              help="Lake layer. Auto-picked from where the interval lives (TICK = raw, bars = derived).")
@click.option("-b", "--source", default=None, help="Data source, e.g. dukascopy.")
@click.option("-m", "--market", default=None, help="Market, e.g. forex.")
@click.option("-i", "--symbol", "symbols", multiple=True,
              help="Symbol(s): repeat or comma-separate (-i EURJPY,USDJPY), or ALL.")
@click.option("-t", "--interval", default=None, help="Interval, e.g. TICK, 1MIN, 1HOUR.")
@click.option("-y", "--years", type=YEARS, default=None, help="Year(s): 2024, 2020-2024, 2020,2023, or ALL.")
@click.option("-n", "--limit", type=int, default=1000, show_default=True, help="Rows to select; 0 = no limit.")
@click.option("--auto", is_flag=True, default=False, help="Never prompt; missing values are an error.")
def query(layer, source, market, symbols, interval, years, limit, auto):
    """ Select from the lake: summary statistics + the first 5 rows. """
    lake = get_lake()
    sel = resolve(lake, layer=layer, source=source, market=market, symbols=split_symbols(symbols),
                  interval=interval, years=years, auto=auto)

    full = sel.scan(lake)                       # whole selection (lazy)
    lf = full.head(limit) if limit else full    # what we actually pull
    t0 = time.perf_counter()
    per_file = summary(full)
    df = lf.collect()
    elapsed = time.perf_counter() - t0

    tcol = time_col(df.columns)
    console.print(Panel(
        f"[bold]{sel.label()}[/]\n"
        f"files: {len(sel.files(lake))}   rows in selection: {per_file['rows'].sum():,}   "
        f"rows pulled: {df.height:,}{'' if limit else ' (no limit)'}   {elapsed:.2f}s\n"
        + (f"time: {df[tcol].min()} -> {df[tcol].max()} (pulled rows)" if tcol and df.height else ""),
        title=f"[cyan bold]{banner(PROJECT.key)}[/]", title_align="left",
    ))
    console.print(_summary_table(per_file))
    console.print(_describe_table(df))
    console.print("[bold]head(5)[/]")
    console.print(_df(df.head(5)))


@cli.command()
def tree():
    """ What's in the lake: layer / source / market / symbol / interval -> years. """
    from fxtlab.apps.research.examples.common.lake import lake_keys

    lake = get_lake()
    rows: dict[tuple, list[int]] = {}
    for lt, k in lake_keys(lake):
        rows.setdefault((lt, k.source, k.market, k.symbol, k.interval), []).append(k.year)
    t = Table(title=f"lake: {lake.root}", title_justify="left")
    for c in ("layer", "source", "market", "symbol", "interval", "years"):
        t.add_column(c)
    for key, ys in sorted(rows.items()):
        ys = sorted(ys)
        span = f"{ys[0]}" if len(ys) == 1 else f"{ys[0]}-{ys[-1]} ({len(ys)})"
        t.add_row(*key, span)
    console.print(t)


#!================================================================================(80)
#! gogogogog
#!--------------------------------------------------------------------------------(80)
if __name__ == "__main__":
    cli()
