"""The fxt data lake source type (spec 31; `fxt-data-lake-overview.md` §13).

Read-only, DuckDB only, one setting: the lake root (the folder holding `raw/` and `derived/`).
Bars come from `derived/source=…/market=…/symbol=…/interval=…/year=YYYY/SYMBOL-YYYY.parquet`.
"""

from __future__ import annotations

import threading
from datetime import timezone
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel, Field

from ..core.data import BAR_SCHEMA, Interval
from .api import Inventory, SourceError, SourceType

# lake interval names (dukascopy_python) <-> app intervals
LAKE_INTERVALS = {"1MIN": Interval.M1, "5MIN": Interval.M5, "15MIN": Interval.M15, "1HOUR": Interval.H1}
APP_TO_LAKE = {v: k for k, v in LAKE_INTERVALS.items()}
_PART = r"[A-Za-z0-9_.\-]+"


class LakeParams(BaseModel):
    root: str = Field("", title="Lake root",
                      description="The folder that contains raw/ and derived/, e.g. /mnt/nvme/fxt-data/lake.",
                      json_schema_extra={"browse": "folder"})
    price: Literal["mid", "bid", "ask"] = Field(
        "mid", title="Price", description="Which prices the candles show.",
        json_schema_extra={"labels": {"mid": "Mid (bid + ask) / 2", "bid": "Bid", "ask": "Ask"}})
    source: str = Field("dukascopy", title="Source partition", pattern=f"^{_PART}$")
    market: str = Field("forex", title="Market partition", pattern=f"^{_PART}$")
    skip_failed: bool = Field(False, title="Skip files that failed their checks",
                              description="Hide yearly files whose footer metadata records a failed check.")


class LakeNative:
    def __init__(self, params: LakeParams):
        if not params.root.strip():
            raise SourceError("Set the lake root folder")
        self.p = params
        self.root = Path(params.root).expanduser().resolve()
        if not (self.root / "derived").is_dir():
            raise SourceError(f"{self.root} is not an fxt lake root (it has no derived/ folder)")
        import duckdb
        self._con = duckdb.connect()                   # in-memory: nothing is ever written to the lake
        self._con.sql("SET TimeZone = 'UTC'")
        self._lock = threading.Lock()
        self._files: dict[tuple[str, Interval], dict[int, Path]] = {}
        self._failed: set[Path] = set()
        self._scan()

    # ---------------------------------------------------------------- inventory

    def _base(self) -> Path:
        return self.root / "derived" / f"source={self.p.source}" / f"market={self.p.market}"

    def _scan(self) -> None:
        files: dict[tuple[str, Interval], dict[int, Path]] = {}
        # custom series (lake/custom, overview §4a) are named "<series>:<symbol>", e.g. fxew8:EUR
        custom = self.root / "custom"
        if custom.is_dir():
            for f in custom.glob(f"series=*/source={self.p.source}/symbol=*/interval=*/year=*/*.parquet"):
                try:
                    series = f.parts[-6].split("=", 1)[1]
                    sym = f.parts[-4].split("=", 1)[1]
                    ival = LAKE_INTERVALS.get(f.parts[-3].split("=", 1)[1])
                    year = int(f.parts[-2].split("=", 1)[1])
                except (IndexError, ValueError):
                    continue
                if ival is None or f.name != f"{series}-{sym}-{year}.parquet":
                    continue
                files.setdefault((f"{series}:{sym}", ival), {})[year] = f
        base = self._base()
        if base.is_dir():
            for f in base.glob("symbol=*/interval=*/year=*/*.parquet"):
                try:
                    sym = f.parts[-4].split("=", 1)[1]
                    ival = LAKE_INTERVALS.get(f.parts[-3].split("=", 1)[1])
                    year = int(f.parts[-2].split("=", 1)[1])
                except (IndexError, ValueError):
                    continue
                if ival is None or f.name != f"{sym}-{year}.parquet":
                    continue
                files.setdefault((sym, ival), {})[year] = f
        self._files = files
        self._failed = self._failed_files() if self.p.skip_failed and files else set()

    def _failed_files(self) -> set[Path]:
        listing = ", ".join(f"'{_q(f.as_posix())}'" for years in self._files.values() for f in years.values())
        try:
            rows = self._con.sql(f"""
                SELECT file_name,
                       list_has_any(json_extract_string(decode(value)::JSON, '$.checks[*].status'),
                                    ['fail', 'error']) AS failed
                FROM parquet_kv_metadata([{listing}])
                WHERE decode(key) = 'fxt-data:json'
            """).fetchall()
        except Exception:
            return set()
        return {Path(name).resolve() for name, failed in rows if failed}

    @property
    def native(self) -> frozenset[Interval]:
        return frozenset(i for _, i in self._files) or frozenset({Interval.M1, Interval.H1})

    def inventory(self) -> Inventory:
        out: Inventory = {}
        for (sym, ival), years in self._files.items():
            usable = sorted(y for y, f in years.items() if f.resolve() not in self._failed)
            if usable:
                out.setdefault(sym, {})[ival] = usable
        return out

    def check(self) -> list[str]:
        self._scan()
        if not self._files:
            return [f"No bar files under {self._base()}"]
        problems = []
        if self._failed:
            problems.append(f"{len(self._failed)} file(s) failed their checks and are skipped")
        return problems

    def describe(self) -> str:
        inv = self.inventory()
        if not inv:
            return "no bars found"
        years = sorted({y for ivs in inv.values() for ys in ivs.values() for y in ys})
        plain = [s for s in inv if ":" not in s]
        series = sorted({s.split(":")[0] for s in inv if ":" in s})
        parts = [f"{len(plain)} symbols"] if plain else []
        parts += [f"series {', '.join(series)}"] if series else []
        return f"{', '.join(parts)}, {years[0]}–{years[-1]}"

    # ---------------------------------------------------------------- bars

    def bars(self, symbol, interval, start, end, seed=None) -> pl.DataFrame:
        years = self._files.get((symbol, interval))
        if not years:
            if not any(s == symbol for s, _ in self._files):
                raise SourceError(f"The lake has no {symbol} bars")
            raise SourceError(f"The lake has no {symbol} {APP_TO_LAKE.get(interval, interval.value)} bars")
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        paths = [years[y].as_posix() for y in range(start.year, end.year + 1)
                 if y in years and years[y].resolve() not in self._failed]
        if not paths:
            return pl.DataFrame(schema=BAR_SCHEMA)
        custom = ":" in symbol                       # custom series have the index as mid_* only
        side = "mid" if custom else self.p.price
        volume = "0.0" if custom else "CAST(tick_count AS DOUBLE)"
        listing = ", ".join(f"'{_q(p)}'" for p in paths)
        sql = f"""
            SELECT time,
                   {side}_open AS open, {side}_high AS high, {side}_low AS low, {side}_close AS close,
                   {volume} AS volume
            FROM read_parquet([{listing}], hive_partitioning = false)
            WHERE time >= $start AND time < $end
            ORDER BY time
        """
        with self._lock:
            df = self._con.sql(sql, params={"start": start, "end": end}).pl()
        return df.with_columns(pl.col("time").cast(BAR_SCHEMA["time"]))

    def close(self) -> None:
        try:
            self._con.close()
        except Exception:
            pass


def _q(s: str) -> str:
    return s.replace("'", "''")


class LakeType(SourceType):
    id = "fxt-lake"
    name = "fxt data lake"
    description = "Bars from a local fxt data lake (yearly Parquet files), read with DuckDB."
    Params = LakeParams

    def open(self, params, secrets):
        return LakeNative(params)

    def summary(self, params) -> str:
        return f"{params.root or '(no folder)'} · {params.price}"
