"""DownloadSource: does everything about downloading except knowing where from."""

from __future__ import annotations

import os
import queue
import threading
import time
import zipfile
from abc import abstractmethod
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

import numpy as np

from fxtcharts import Bars

from .base import Cancelled, Prices, PriceSide, QuoteBars, Report, Source, SourceError, Wanted

HOUR, DAY = 3600, 86_400


class Part(NamedTuple):
    """One file of the cache: a symbol's month, or its year if the bars are hourly or longer."""

    symbol: str
    label: str
    start: int
    end: int
    path: Path


class DownloadSource(Source):
    """A source whose prices are fetched once and then read from its folder.

    A subclass has `symbols()` and `fetch()`. Files are complete months or years, so sessions with
    overlapping dates share them. They can be deleted at any time and are then fetched again.
    """

    downloads = True
    parallel = 4                      # downloads at the same time

    def __init__(self, name: str, folder: Path, resolution: int, price: PriceSide = "mid"):
        """`folder` must differ for settings that change what fetch() returns."""
        self.name = name
        self.folder = folder
        self.resolution = resolution
        self.price: PriceSide = price

    @abstractmethod
    def fetch(self, symbol: str, start: int, end: int) -> tuple[QuoteBars, np.ndarray]:
        """The bars and their volume from `start` up to `end`; none if there are none. Any error may be raised.

        Called from several threads. Use a timeout, and QuoteBars.around(bars, 0) if there is one price only.
        """

    # ------------------------------------------------------------------ the cache

    def _parts(self, symbol: str, start: int, end: int) -> Iterator[Part]:
        yearly = self.resolution >= HOUR
        at = datetime.fromtimestamp(start, UTC)
        year, month = at.year, 1 if yearly else at.month
        folder = self.folder / quote(symbol, safe="")
        while (first := int(datetime(year, month, 1, tzinfo=UTC).timestamp())) < end:
            label = str(year) if yearly else f"{year}-{month:02}"
            year, month = (year + 1, 1) if yearly or month == 12 else (year, month + 1)
            last = int(datetime(year, month, 1, tzinfo=UTC).timestamp())
            yield Part(symbol, label, first, last, folder / f"{label}.npz")

    def _missing(self, wanted: Sequence[Wanted]) -> list[Part]:
        out: dict[Path, Part] = {}
        now = time.time()
        for w in wanted:
            for part in self._parts(w.symbol, w.start, w.end):
                if part.start >= now:
                    continue
                needed = min(part.end, w.end)                       # a month that wasn't over yet may be too short
                if not part.path.exists() or part.path.stat().st_mtime < min(needed + DAY, now - DAY):
                    out[part.path] = part
        return list(out.values())

    def _store(self, part: Part) -> None:
        quotes, volume = self.fetch(part.symbol, part.start, part.end)
        keep = (quotes.time >= part.start) & (quotes.time < part.end)
        columns = np.array([*quotes.bid, *quotes.ask, volume], dtype=np.float64).reshape(9, -1)[:, keep]
        part.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = part.path.with_suffix(f".{threading.get_ident()}.tmp")
        try:
            with tmp.open("wb") as f:
                np.savez_compressed(f, time=np.asarray(quotes.time, dtype=np.int64)[keep], columns=columns)
            os.replace(tmp, part.path)
        finally:
            tmp.unlink(missing_ok=True)

    def _read(self, symbol: str, start: int, end: int) -> tuple[QuoteBars, np.ndarray]:
        times, columns = [np.empty(0, np.int64)], [np.empty((9, 0))]
        for part in self._parts(symbol, start, end):
            if not part.path.exists():
                continue
            try:
                with np.load(part.path) as d:
                    times.append(d["time"])
                    columns.append(d["columns"])
            except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
                raise SourceError(f"{self.name}: the file {part.path} is damaged. Delete it to download it again.") from exc
        t, c = np.concatenate(times), np.concatenate(columns, axis=1)
        inside = slice(*np.searchsorted(t, (start, end)))
        c = c[:, inside]
        return QuoteBars(t[inside], Prices(*c[:4]), Prices(*c[4:8])), c[8]

    # ------------------------------------------------------------------ as a source

    def candles(self, symbol: str, start: int, end: int) -> Bars:
        quotes, volume = self._read(symbol, start, end)
        return quotes.candles(self.price, volume)

    def quotes(self, symbol: str, start: int, end: int) -> QuoteBars:
        return self._read(symbol, start, end)[0]

    def prepare(self, wanted: Sequence[Wanted], report: Report) -> None:
        missing = self._missing(wanted)
        if not missing:
            return
        todo: queue.SimpleQueue[Part] = queue.SimpleQueue()
        done: queue.SimpleQueue[tuple[Part, Exception | None]] = queue.SimpleQueue()
        stop = threading.Event()
        for part in missing:
            todo.put(part)

        def work() -> None:
            while not stop.is_set():
                try:
                    part = todo.get_nowait()
                except queue.Empty:
                    return
                try:
                    self._store(part)
                    done.put((part, None))
                except Exception as exc:                            # whatever a plugin's library raises
                    done.put((part, exc))

        # Daemon threads: a download that hangs must not keep the app from closing.
        for _ in range(min(self.parallel, len(missing))):
            threading.Thread(target=work, daemon=True).start()
        count, text = 0, f"{missing[0].symbol} {missing[0].label}"
        try:
            while count < len(missing):
                report(count / len(missing), text)
                try:
                    part, problem = done.get(timeout=0.2)
                except queue.Empty:
                    continue
                if isinstance(problem, Cancelled):
                    raise problem
                if problem is not None:
                    raise SourceError(f"{self.name} couldn't download {part.symbol} for {part.label}. "
                                      f"{type(problem).__name__}: {problem}") from problem
                count, text = count + 1, f"{part.symbol} {part.label}"
            report(1.0, text)
        finally:
            stop.set()
