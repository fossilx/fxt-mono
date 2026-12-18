#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p05_wicktator: cli

    pixi run research manual p05_wicktator import ~/Downloads/wickvip-site.zip   # parse once (private: data/export/)
    pixi run research manual p05_wicktator import ~/Downloads/wickvip-site.zip --media   # + chart images (trainer)
    pixi run research manual p05_wicktator calls                                 # what was extracted
    pixi run research manual p05_wicktator run                                   # the pre-registered run
    pixi run research manual p05_wicktator run --trigger post                    # secondary: enter at the post
    pixi run research manual p05_wicktator run --synthetic --seeds 4             # plumbing check, no lake
    pixi run research manual p05_wicktator show
    pixi run research manual p05_wicktator brief HASH

Results go to runs/manual/p05_wicktator/results/<hash>/ (no message text in them).
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json
from pathlib import Path

import click
import polars as pl
from rich.console import Console
from rich.table import Table

from . import PROJECT, results_dir

__all__ = ["cli"]

console = Console()


def _export_dir() -> Path:
    return PROJECT.paths().data.ensure().dir("export")


def _load():
    from .calls import index_calls, pair_setups
    from .export import load_export
    d = _export_dir()
    msgs = load_export(d)
    meta = json.loads((d / "export.json").read_text())
    return msgs, meta, pair_setups(msgs), index_calls(msgs)


def _table(df: pl.DataFrame) -> Table:
    t = Table(*df.columns)
    for r in df.iter_rows():
        t.add_row(*(f"{v:+.3f}" if isinstance(v, float) else str(v) for v in r))
    return t


@click.group()
def cli():
    """ The wicktator channel's calls vs our data. """


@cli.command("import")
@click.argument("path", type=click.Path(exists=True, path_type=Path))
@click.option("--media", is_flag=True, help="also copy the chart images (for the trainer) into data/export/media/")
def import_(path: Path, media: bool):
    """ Parse a tg-archive export (zip or site folder) into data/export/. """
    from .export import extract_media, read_site, save_export
    msgs = read_site(path)
    out = save_export(msgs, _export_dir(), source=path.name)
    meta = json.loads((out.parent / "export.json").read_text())
    console.print(f"{meta['messages']} messages, {meta['first']} -> {meta['last']}, export {meta['export_hash']}")
    if media:
        console.print(f"{extract_media(path, out.parent / 'media')} images copied to {out.parent / 'media'}")
    console.print(f"saved in {out.parent}")


@cli.command()
def calls():
    """ Counts of the extracted pair setups and index calls. """
    _msgs, meta, setups, idx = _load()
    console.print(f"export {meta['export_hash']}: {setups.height} pair setups, {idx.height} index calls")
    console.print(_table(setups.group_by("symbol").agg(
        (pl.col("side") == 1).sum().alias("long"), (pl.col("side") == -1).sum().alias("short"),
        pl.len().alias("n")).sort("n", descending=True)))
    console.print(_table(idx.group_by("currency").agg(
        (pl.col("bias") == 1).sum().alias("bullish"), (pl.col("bias") == -1).sum().alias("bearish"),
        (pl.col("bias") == 0).sum().alias("neutral")).sort("currency")))
    console.print(_table(setups.group_by(pl.col("time").dt.strftime("%Y-%m").alias("month")).len().sort("month")))


@cli.command()
@click.option("--trigger", type=click.Choice(["break", "post"]), default="break", show_default=True)
@click.option("--window", "window_hours", default=72, show_default=True, help="hours to wait for the break")
@click.option("--seeds", default=49, show_default=True, help="random-side controls")
@click.option("--perms", default=2000, show_default=True, help="shuffled-side permutations (test 1)")
@click.option("--tz-offset", default=0, show_default=True, help="hours added to every message time")
@click.option("--synthetic", is_flag=True, help="random walks instead of the lake (a separate hash)")
@click.option("--no-save", is_flag=True)
def run(trigger, window_hours, seeds, perms, tz_offset, synthetic, no_save):
    """ Test 1 (direction) and test 2 (trades vs random sides). """
    from fxtlake.services import get_lake

    from .config import WickConfig
    from .study import run_study

    _msgs, meta, setups, idx = _load()
    cfg = WickConfig(export_hash=meta["export_hash"], trigger=trigger, window_hours=window_hours,
                     random_seeds=seeds, permutations=perms, tz_offset_hours=tz_offset,
                     data="synthetic" if synthetic else "lake")
    with console.status(cfg.label()) as status:
        res = run_study(None if synthetic else get_lake(), cfg, setups, idx,
                        progress=lambda m: status.update(f"{cfg.label()}: {m}"))
    for title, df in (("test 1: direction", res.direction()), ("test 2: real vs random sides", res.vs_random())):
        if df.height:
            console.print(f"[bold]{title}[/bold]")
            console.print(_table(df))
    for line in res.conclusions():
        console.print(f"- {line}")
    if not no_save:
        console.print(f"saved in {res.save(results_dir())}")


@cli.command()
def show():
    """ Saved results. """
    t = Table("hash", "created", "label")
    for d in sorted(results_dir().glob("*/summary.json")):
        m = json.loads(d.read_text())
        t.add_row(m["hash"], m["created"], m["label"])
    console.print(t)


@cli.command()
@click.argument("hash_")
def brief(hash_):
    """ One result as markdown. """
    p = results_dir() / hash_ / "brief.md"
    if not p.exists():
        raise click.ClickException(f"no result {hash_}")
    console.print(p.read_text())
