#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom.build

Builds one (series, source, interval, year) at a time: all of the series' symbols together,
since they come out of the same calculation.

    state, reason = series_state(lake, defn, "dukascopy", "1HOUR", 2024)
    run = run_series(lake, defn, "dukascopy", "1HOUR", 2024)

    1MIN        reads lake/derived 1MIN bars of every input symbol, same year
    coarser     reads the series' own 1MIN files, same year

Same states and outcomes as derived jobs (fxtlake.derived.jobs). "Current" means: every
symbol's file exists and passed its checks, and carries today's definition, method version
and exactly the inputs now in the lake (same paths and sha256).

Checks run on the frames in memory, then each file is written once with its metadata.
Files whose checks failed are written too, marked as failed, as for bars.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import reduce
from pathlib import Path

import polars as pl

from fxtlake.core.checks import Check, CheckReport, run_checks
from fxtlake.core.io.hash_cache import HashCache
from fxtlake.core.versioned import TYPE_KEY
from fxtlake.derived.bars import get_interval
from fxtlake.derived.jobs import Outcome, State, hash_cache
from fxtlake.derived.meta import year_period
from fxtlake.models import CheckedMeta, CheckRecord, SeriesKey, SeriesMeta, Transform, get_meta_io, get_store, input_ref
from fxtlake.paths import CustomKey, Lake, LakeKey
from fxtlake.schemas import BAR_OHLC, BAR_TIME, check_schema

from .base import BASE_INTERVAL, SeriesDef, resample_series

__all__ = ["SeriesRun", "input_files", "output_files", "run_series", "series_state", "source_years"]

LogFn = Callable[[str], None]


@dataclass(frozen=True)
class SeriesRun:
    outcome: Outcome
    report: CheckReport
    elapsed: float
    error: str = ""
#


#!================================================================================(80)
#! files
#!--------------------------------------------------------------------------------(80)
def input_files(lake: Lake, defn: SeriesDef, source: str, interval: str, year: int) -> dict[str, Path]:
    """ {symbol: file} this build reads (whether or not they exist). """
    if interval not in defn.intervals:
        raise ValueError(f"{defn.name} has no {interval}; it has {', '.join(defn.intervals)}")
    if interval == BASE_INTERVAL:
        return {s: lake.derived.file(LakeKey(source=source, market=defn.market, symbol=s,
                                             interval=BASE_INTERVAL, year=year)) for s in defn.input_symbols}
    return output_files(lake, defn, source, BASE_INTERVAL, year)


def output_files(lake: Lake, defn: SeriesDef, source: str, interval: str, year: int) -> dict[str, Path]:
    """ {symbol: file} this build writes. """
    return {s: lake.custom.file(CustomKey(series=defn.name, source=source, symbol=s, interval=interval, year=year))
            for s in defn.out_symbols}


def source_years(lake: Lake, defn: SeriesDef, source: str) -> list[int]:
    """ Years with 1MIN bars for at least one input symbol. """
    found = lake.derived.scan(source=source, market=defn.market, interval=BASE_INTERVAL)
    return sorted({k.year for k, _p in found if k.symbol in defn.input_symbols})


def _read_meta(path: Path):
    """ The file's metadata model, or None if it has none. """
    return get_meta_io().read_meta(path) if TYPE_KEY in get_store().read_meta(path) else None


#!================================================================================(80)
#! up to date?
#!--------------------------------------------------------------------------------(80)
def series_state(lake: Lake, defn: SeriesDef, source: str, interval: str, year: int, *,
                 hasher: HashCache | None = None, verify_inputs: bool = True) -> tuple[State, str]:
    """ (state, reason) of the whole set of files. verify_inputs=False skips the sha256
        comparison (fast, but can't see an input that changed in place).
    """
    outs = output_files(lake, defn, source, interval, year)
    missing = [s for s, p in outs.items() if not p.exists()]
    if missing:
        return State.MISSING, "no output" if len(missing) == len(outs) else f"no file for {', '.join(missing)}"

    hasher = hasher or hash_cache(lake.root)
    now = {p.resolve().relative_to(lake.root.resolve()).as_posix(): p
           for p in input_files(lake, defn, source, interval, year).values() if p.exists()}
    failed: list[str] = []
    for sym, path in outs.items():
        try:
            meta = _read_meta(path)
        except Exception as e:
            return State.STALE, f"{sym}: meta unreadable: {type(e).__name__}"
        if not isinstance(meta, SeriesMeta):
            return State.STALE, f"{sym}: no SeriesMeta"
        if meta.definition_hash != defn.definition_hash:
            return State.STALE, f"built from another definition of {defn.name} (changed parameters need a new name)"
        if (meta.transform.name, meta.transform.version) != defn.TRANSFORM:
            name, version = defn.TRANSFORM
            return State.STALE, f"method {meta.transform.name}@{meta.transform.version}, current is {name}@{version}"
        #! a coarser file reads only its own symbol's 1MIN file
        want = set(now) if interval == BASE_INTERVAL else {r for r in now if f"/symbol={sym}/" in r}
        used = {r.path for r in meta.inputs}
        if used != want:
            return State.STALE, f"{sym}: inputs added or removed: {', '.join(sorted(used ^ want))}"
        if verify_inputs and (bad := [r.path for r in meta.inputs if hasher.sha256(now[r.path]) != r.sha256]):
            return State.STALE, f"input changed since the build: {bad[0]}" + (f" (+{len(bad) - 1})" if bad[1:] else "")
        if not meta.passed:
            failed += [c.name for c in meta.failed_checks if c.name not in failed]
    return (State.FAILED, "checks failed: " + ", ".join(failed)) if failed else (State.CURRENT, "")


#!================================================================================(80)
#! checks
#!--------------------------------------------------------------------------------(80)
def _input_checks(lake: Lake, defn: SeriesDef, source: str, interval: str, year: int) -> list[Check]:
    """ Run before building; a failure blocks the build unless forced. """
    files = input_files(lake, defn, source, interval, year)

    def there(_):
        gone = [s for s, p in files.items() if not p.exists()]
        return not gone, f"{len(files) - len(gone)} of {len(files)}" + (f"; missing {', '.join(gone)}" if gone else "")

    def passed(_):
        bad = []
        for s, p in files.items():
            if p.exists():
                meta = _read_meta(p)
                if not isinstance(meta, CheckedMeta) or not meta.passed:
                    bad.append(s)
        return not bad, ", ".join(bad)

    def same_definition(_):
        """ Existing files under this name, any year, must come from the same definition. """
        for key, p in lake.custom.scan(series=defn.name):
            meta = _read_meta(p)
            if isinstance(meta, SeriesMeta) and meta.definition_hash != defn.definition_hash:
                return False, f"{key.filename} was built from {meta.definition_hash}, this is {defn.definition_hash}"
        return True, defn.definition_hash

    return [Check("every input file exists", there, group="input"),
            Check("inputs' own checks passed", passed, group="input"),
            Check("name still means the same definition", same_definition, group="input")]


def _frame_checks(defn: SeriesDef, frames: dict[str, pl.DataFrame], interval: str, year: int) -> list[Check]:
    """ Checks that hold for any series, over all its symbols at once. """
    g, (lo, hi) = "series", year_period(year)

    def each(fn: Callable[[pl.DataFrame], bool]) -> Callable:
        def run(_):
            bad = [s for s, df in frames.items() if not fn(df)]
            return not bad, ", ".join(bad)
        return run

    def rows(_):
        n = {s: df.height for s, df in frames.items()}
        return min(n.values()) > 0, f"{min(n.values()):,} rows" + ("" if len(set(n.values())) == 1 else f" to {max(n.values()):,}")

    def finite(df: pl.DataFrame) -> bool:
        floats = [c for c, t in df.schema.items() if t.is_float()]
        return not sum(df.null_count().row(0)) and all(df[c].is_finite().all() for c in floats)

    def ohlc(df: pl.DataFrame) -> bool:
        o, h, l, c = (pl.col(f"mid_{x}") for x in BAR_OHLC)
        return df.filter((l > h) | ~o.is_between(l, h) | ~c.is_between(l, h) | (l <= 0)).is_empty()

    checks = [
        Check("has rows", rows, group=g),
        Check("schema as declared", each(lambda d: not check_schema(d.schema, defn.schema(), exact=True)), group=g),
        Check("time sorted and unique", each(
            lambda d: d[BAR_TIME].is_sorted() and d[BAR_TIME].n_unique() == d.height), group=g),
        Check("time aligned to interval", each(
            lambda d: bool((d[BAR_TIME].dt.truncate(get_interval(interval).every) == d[BAR_TIME]).all())), group=g),
        Check("timestamps within folder year", each(
            lambda d: d.is_empty() or (d[BAR_TIME].min() >= lo and d[BAR_TIME].max() < hi)), group=g),
        Check("no null, nan or inf", each(finite), group=g),
    ]
    if all(f"mid_{x}" in defn.COLUMNS for x in BAR_OHLC):
        checks.append(Check("OHLC consistent and positive", each(ohlc), group=g))
    return checks


def _resample_checks(defn: SeriesDef, frames: dict[str, pl.DataFrame], minutes: dict[str, pl.DataFrame],
                     interval: str) -> list[Check]:
    def recompute(_):
        """ Rebuild every bar by truncating times (a different path from the build). """
        every = get_interval(interval).every
        bad = [
            s for s, df in frames.items()
            if not df.equals(
                minutes[s].group_by(pl.col(BAR_TIME).dt.truncate(every).alias("bar"))
                .agg(getattr(pl.col(c).sort_by(BAR_TIME), how)() for c, (_t, how) in defn.COLUMNS.items())
                .rename({"bar": BAR_TIME}).sort(BAR_TIME).cast(dict(defn.schema())).select(df.columns))
        ]
        return not bad, ", ".join(bad)
    return [Check("every bar matches its 1MIN rows", recompute, group="series")]


#!================================================================================(80)
#! build
#!--------------------------------------------------------------------------------(80)
def _load_closes(files: dict[str, Path]) -> pl.DataFrame:
    """ `time` + one mid_close column per input symbol, on the union of their times. """
    frames = [pl.scan_parquet(p, hive_partitioning=False).select(BAR_TIME, pl.col("mid_close").alias(s)).collect()
              for s, p in files.items()]
    times = pl.concat([f.select(BAR_TIME) for f in frames]).unique().sort(BAR_TIME)
    return reduce(lambda acc, f: acc.join(f, on=BAR_TIME, how="left", maintain_order="left"), frames, times)


def run_series(lake: Lake, defn: SeriesDef, source: str, interval: str, year: int, *,
               force: bool = False, log: LogFn = lambda _m: None) -> SeriesRun:
    """ input checks -> build -> checks -> write + stamp, for one year. Never raises.
        force=True builds even if an input check failed (recorded in the metadata).
    """
    t0 = time.perf_counter()
    report = CheckReport()

    def done(outcome: Outcome, error: str = "") -> SeriesRun:
        return SeriesRun(outcome, report, time.perf_counter() - t0, error)

    try:
        report = run_checks(_input_checks(lake, defn, source, interval, year), None)
        files = {s: p for s, p in input_files(lake, defn, source, interval, year).items() if p.exists()}
        if not files or not (report.ok or force):
            return done(Outcome.BLOCKED)

        log(f"reading {len(files)} files")
        #! hash before reading: if an input is replaced meanwhile, the output shows up as stale
        hasher = hash_cache(lake.root)
        refs = {s: input_ref(p, lake.root, hasher.sha256) for s, p in files.items()}
        if interval == BASE_INTERVAL:
            closes = _load_closes(files)
            log("computing")
            frames = defn.compute(closes)
            extra = defn.method_checks(frames, closes)
        else:
            minutes = {s: pl.read_parquet(p, hive_partitioning=False) for s, p in files.items()}
            frames = {s: resample_series(df, defn, interval) for s, df in minutes.items()}
            extra = _resample_checks(defn, frames, minutes, interval)

        log("checking")
        report = report.merge(run_checks([*_frame_checks(defn, frames, interval, year), *extra], None))
        records = tuple(CheckRecord.from_result(k, r) for k, r in report.results.items())
        start, end = year_period(year)
        name, version = defn.TRANSFORM
        log("writing")
        for sym, path in output_files(lake, defn, source, interval, year).items():
            if sym not in frames:
                continue
            meta = SeriesMeta(
                dataset=SeriesKey(series=defn.name, source=source, symbol=sym, interval=interval),
                start=start, end=end,
                inputs=tuple(refs.values()) if interval == BASE_INTERVAL else (refs[sym],),
                transform=Transform(name=name, version=version,
                                    params={} if interval == BASE_INTERVAL else {"resampled_from": BASE_INTERVAL}),
                checks=records, rows=frames[sym].height,
                definition=defn.definition(), definition_hash=defn.definition_hash,
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            get_meta_io().write(frames[sym], path, meta, overwrite=True)          # atomic (tmp + rename)
        return done(Outcome.PASSED if report.ok else Outcome.FAILED)
    except Exception as exc:
        return done(Outcome.ACTION_FAILED, f"{type(exc).__name__}: {exc}")
#-
