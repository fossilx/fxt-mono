#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.apps.custom: build our own time series (fxtlake.custom.SERIES) into lake/custom.

    pixi run custom list                        registered series
    pixi run custom status fxew8 -y ALL         up-to-date state per year
    pixi run custom build fxew8 -y 2024         1MIN, then 1HOUR from it
    pixi run custom build ALL -y ALL            everything that isn't up to date

`build` skips years that are up to date unless --rebuild is given. It needs the inputs'
1MIN bars, so run `pixi run derive build` first.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich.text import Text

from fxtlake.custom import SERIES, SeriesDef, get_series, run_series, series_state, source_years
from fxtlake.derived.jobs import Outcome, State
from fxtlake.paths import Lake

from fxtlake.apps.ingest.options import ALL, YEARS

__all__ = ["cli"]

console = Console()

STATE_STYLE = {State.CURRENT: "green", State.STALE: "yellow", State.FAILED: "red", State.MISSING: "dim"}


#!================================================================================(80)
#! selection
#!--------------------------------------------------------------------------------(80)
def _series(names: tuple[str, ...]) -> list[SeriesDef]:
    if not names:
        raise click.UsageError(f"Name a series (or ALL): {', '.join(SERIES)}")
    if any(n.upper() == ALL for n in names):
        return list(SERIES.values())
    try:
        return [get_series(n) for n in names]
    except KeyError as e:
        raise click.UsageError(str(e.args[0])) from None


def _years(lake: Lake, defn: SeriesDef, source: str, years) -> list[int]:
    have = source_years(lake, defn, source)
    if not have:
        raise click.UsageError(f"{defn.name}: no 1MIN bars from {source} in {lake.derived.root}")
    picked = have if years == ALL else [y for y in years if y in have]
    if not picked:
        raise click.UsageError(f"{defn.name}: no input for those years. In the lake: {', '.join(map(str, have))}")
    return picked


#!================================================================================(80)
#! commands
#!--------------------------------------------------------------------------------(80)
@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option("--lake", "lake_dir", type=click.Path(path_type=Path, file_okay=False), default=None,
    help="Lake root (default: settings paths.lake).")
@click.option("-b", "--source", default="dukascopy", show_default=True, help="Whose bars to build from.")
@click.pass_context
def cli(ctx: click.Context, lake_dir: Path | None, source: str) -> None:
    """ Build the custom series in lake/custom. """
    if lake_dir is None:
        from fxtlake.services import get_lake
        lake = get_lake()
    else:
        lake = Lake(root=lake_dir.expanduser().resolve())
    ctx.obj = (lake, source)


_years_opt = click.option("-y", "--years", type=YEARS, required=True,
    help="Year(s): 2024, 2020-2024, 2020,2023, or ALL.")


@cli.command("list")
def list_series() -> None:
    """ Registered series. """
    t = Table(title="custom series", title_justify="left")
    for col in ("series", "description", "symbols", "intervals", "inputs", "definition"):
        t.add_column(col)
    for d in SERIES.values():
        t.add_row(d.name, d.description, " ".join(d.out_symbols), " ".join(d.intervals),
                  f"{len(d.input_symbols)} {d.market}", d.definition_hash)
    console.print(t)


@cli.command()
@click.argument("series", nargs=-1)
@_years_opt
@click.pass_obj
def status(obj, series, years) -> None:
    """ Up-to-date state of each year. """
    lake, source = obj
    for defn in _series(series):
        t = Table(title=defn.name, title_justify="left")
        for col in ("interval", "year", "state", "reason"):
            t.add_column(col)
        for interval in defn.intervals:
            for y in _years(lake, defn, source, years):
                state, reason = series_state(lake, defn, source, interval, y)
                t.add_row(interval, str(y), Text(state.value, STATE_STYLE[state]), reason)
        console.print(t)


@cli.command()
@click.argument("series", nargs=-1)
@_years_opt
@click.option("--rebuild", is_flag=True, default=False, help="Build every selected year, even if up to date.")
@click.option("--force", is_flag=True, default=False,
    help="Build even if an input is missing or failed its checks (recorded; the files count as failed).")
@click.option("--dry", is_flag=True, default=False, help="Show what would be built; build nothing.")
@click.pass_obj
def build(obj, series, years, rebuild, force, dry) -> None:
    """ Build the selected years: 1MIN first, then the coarser intervals from it. """
    lake, source = obj
    ok = True
    for defn in _series(series):
        t = Table(title=defn.name + (" (dry run)" if dry else ""), title_justify="left")
        for col in ("interval", "year", "before", "result", "secs", "detail"):
            t.add_column(col, justify="right" if col in ("year", "secs") else "left")
        with console.status(defn.name) as spinner:
            for y in _years(lake, defn, source, years):
                for interval in defn.intervals:
                    spinner.update(f"{defn.name} {interval} {y}: state")
                    state, reason = series_state(lake, defn, source, interval, y)
                    before = Text(state.value, STATE_STYLE[state])
                    todo = rebuild or state in (State.MISSING, State.STALE)
                    if dry or not todo:
                        ok &= state is not State.FAILED
                        t.add_row(interval, str(y), before, "would build" if todo else "-", "", reason)
                        continue
                    run = run_series(lake, defn, source, interval, y, force=force,
                                     log=lambda m, at=f"{defn.name} {interval} {y}": spinner.update(f"{at}: {m}"))
                    good = run.outcome is Outcome.PASSED
                    ok &= good
                    detail = run.error or "; ".join(f"{k}: {r.detail}" for k, r in run.report.failed.items())
                    t.add_row(interval, str(y), before, Text(run.outcome.value, "green" if good else "red"),
                              f"{run.elapsed:.1f}", detail)
        console.print(t)
    if not ok:
        raise SystemExit(1)


#!================================================================================(80)
#! gogogogog
#!--------------------------------------------------------------------------------(80)
def main() -> None:
    try:
        cli()
    except KeyboardInterrupt:
        console.print("\n[orchid2]KeyboardInterrupt[/]: canceled.")
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
