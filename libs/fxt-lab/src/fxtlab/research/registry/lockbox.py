#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.registry.lockbox`

The global lockbox ledger: `runs/lockbox.db`. A strategy (`strategy_id`) gets
**one** look at the held-out year(s), across every project. The look is recorded
before the run starts, so a run that fails still used it up.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

__all__ = ["LockboxAlreadyUsed", "LockboxLedger"]


class LockboxAlreadyUsed(RuntimeError):
    pass


class LockboxLedger:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path)
        with con:
            con.execute("CREATE TABLE IF NOT EXISTS looks (strategy_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,"
                        " project TEXT NOT NULL, lockbox_year INTEGER, at TEXT NOT NULL)")
        con.close()

    def look(self, strategy_id: str, *, run_id: str, project: str, lockbox_year: int) -> None:
        con = sqlite3.connect(self.path)
        try:
            with con:
                con.execute("INSERT INTO looks VALUES (?,?,?,?,?)",
                            (strategy_id, run_id, project, lockbox_year,
                             datetime.now(UTC).isoformat(timespec="seconds")))
        except sqlite3.IntegrityError:
            prev = self.looks().filter(pl.col("strategy_id") == strategy_id).row(0, named=True)
            raise LockboxAlreadyUsed(f"{strategy_id} already looked at the lockbox: run {prev['run_id']} "
                                     f"({prev['project']}, {prev['at']})") from None
        finally:
            con.close()

    def looks(self) -> pl.DataFrame:
        con = sqlite3.connect(self.path)
        try:
            cur = con.execute("SELECT strategy_id, run_id, project, lockbox_year, at FROM looks ORDER BY at")
            return pl.DataFrame(cur.fetchall(), schema=[d[0] for d in cur.description], orient="row")
        finally:
            con.close()
