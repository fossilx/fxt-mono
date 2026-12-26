#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.registry.db`

The project's experiment registry: `runs/<group>/<project>/experiments.db`.

    runs           one row per evaluation (= one trial unless purpose = control); failed runs too
    run_configs    every component config a run used, by role (typeid, hash, payload)
    run_artifacts  every stored artifact a run read, by symbol and role
    metrics        fold (null = overall), label, name, value

Row-level outputs (predictions) live in `artifacts/<run_id>/predictions.parquet`;
the registry stores summaries and pointers only. Runs whose trades are identical
(`trades_hash`) count as one trial.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

__all__ = ["SCHEMA_VERSION", "Registry", "RunRecord", "group_trials"]

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    project      TEXT NOT NULL,
    experiment   TEXT NOT NULL,
    spec_hash    TEXT NOT NULL,
    strategy_id  TEXT NOT NULL,
    symbols      TEXT NOT NULL,          -- JSON list
    purpose      TEXT NOT NULL,          -- trial | control
    is_lockbox   INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL,          -- running | done | failed
    trades_hash  TEXT,
    error        TEXT,
    notes        TEXT,
    code_version TEXT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT
);
CREATE TABLE IF NOT EXISTS run_configs (
    run_id       TEXT NOT NULL REFERENCES runs,
    role         TEXT NOT NULL,
    typeid       TEXT NOT NULL,
    config_hash  TEXT NOT NULL,
    config_json  TEXT NOT NULL,
    PRIMARY KEY (run_id, role)
);
CREATE TABLE IF NOT EXISTS run_artifacts (
    run_id       TEXT NOT NULL REFERENCES runs,
    symbol       TEXT NOT NULL,
    role         TEXT NOT NULL,
    kind         TEXT NOT NULL,
    artifact_key TEXT NOT NULL,
    status       TEXT NOT NULL,          -- built | rebuilt | reused
    PRIMARY KEY (run_id, symbol, role)
);
CREATE TABLE IF NOT EXISTS metrics (
    run_id       TEXT NOT NULL REFERENCES runs,
    fold         INTEGER,
    label        TEXT,
    name         TEXT NOT NULL,
    value        REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS metrics_key ON metrics (run_id, IFNULL(fold, -1), name);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3)


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    project: str
    experiment: str
    strategy_id: str
    status: str
    purpose: str
    is_lockbox: bool


class Registry:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"{self.path} has schema v{version}; this code knows v{SCHEMA_VERSION}")
            con.executescript(_SCHEMA)
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=30)
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA foreign_keys = ON")
        try:
            with con:
                yield con
        finally:
            con.close()

    #! ---- writing --------------------------------------------------------------------
    def start_run(self, *, project: str, experiment: str, spec_hash: str, strategy_id: str,
                  symbols: Iterable[str], purpose: str = "trial", is_lockbox: bool = False,
                  notes: str = "", code_version: str | None = None, run_id: str | None = None) -> str:
        if purpose not in ("trial", "control"):
            raise ValueError(f"purpose must be trial or control, not {purpose!r}")
        if is_lockbox and purpose == "control":
            raise ValueError("a lockbox run can't be a control")
        rid = run_id or new_run_id()
        with self._connect() as con:
            con.execute("INSERT INTO runs (run_id, project, experiment, spec_hash, strategy_id, symbols, purpose,"
                        " is_lockbox, status, notes, code_version, started_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (rid, project, experiment, spec_hash, strategy_id, json.dumps(sorted(symbols)), purpose,
                         int(is_lockbox), "running", notes, code_version, _now()))
        return rid

    def record_configs(self, run_id: str, configs: dict[str, Any]) -> None:
        """ configs: role -> ComponentConfig. """
        rows = [(run_id, role, c.typeid(), c.config_hash(), json.dumps(c.payload(), sort_keys=True))
                for role, c in configs.items()]
        with self._connect() as con:
            con.executemany("INSERT OR REPLACE INTO run_configs VALUES (?,?,?,?,?)", rows)

    def record_artifacts(self, run_id: str, rows: Iterable[tuple[str, str, str, str, str]]) -> None:
        """ rows: (symbol, role, kind, artifact_key, status). """
        with self._connect() as con:
            con.executemany("INSERT OR REPLACE INTO run_artifacts VALUES (?,?,?,?,?,?)",
                            [(run_id, *r) for r in rows])

    def log_metrics(self, run_id: str, metrics: pl.DataFrame) -> None:
        """ metrics: fold, label, name, value (the Evaluation.metrics layout). """
        rows = [(run_id, r["fold"], r["label"], r["name"], float(r["value"]))
                for r in metrics.iter_rows(named=True) if r["value"] is not None]
        with self._connect() as con:
            con.executemany("INSERT OR REPLACE INTO metrics VALUES (?,?,?,?,?)", rows)

    def finish_run(self, run_id: str, status: str, *, trades_hash: str | None = None, error: str | None = None) -> None:
        if status not in ("done", "failed"):
            raise ValueError(status)
        with self._connect() as con:
            con.execute("UPDATE runs SET status=?, finished_at=?, trades_hash=COALESCE(?, trades_hash), error=?"
                        " WHERE run_id=?", (status, _now(), trades_hash, error, run_id))

    #! ---- reading --------------------------------------------------------------------
    def query(self, sql: str, params: tuple = ()) -> pl.DataFrame:
        with self._connect() as con:
            cur = con.execute(sql, params)
            cols = [d[0] for d in cur.description]
            return pl.DataFrame(cur.fetchall(), schema=cols, orient="row", infer_schema_length=None)

    def runs(self, experiment: str | None = None) -> pl.DataFrame:
        """ One row per run with its headline metrics (overall net_bp, sharpe_ann, auc, dsr). """
        where = "WHERE r.experiment = ?" if experiment else ""
        sql = f"""
            SELECT r.run_id, r.experiment, r.strategy_id, r.symbols, r.purpose, r.is_lockbox, r.status,
                   r.started_at,
                   MAX(CASE WHEN m.name='n_trades' THEN m.value END)   AS n_trades,
                   MAX(CASE WHEN m.name='net_bp' THEN m.value END)     AS net_bp,
                   MAX(CASE WHEN m.name='sharpe_ann' THEN m.value END) AS sharpe_ann,
                   MAX(CASE WHEN m.name='clf_auc' THEN m.value END)    AS clf_auc,
                   MAX(CASE WHEN m.name='psr' THEN m.value END)        AS psr,
                   MAX(CASE WHEN m.name='dsr' THEN m.value END)        AS dsr,
                   MAX(CASE WHEN m.name='n_trials' THEN m.value END)   AS n_trials
            FROM runs r LEFT JOIN metrics m ON m.run_id = r.run_id AND m.fold IS NULL
            {where} GROUP BY r.run_id ORDER BY r.started_at, r.run_id"""
        return self.query(sql, (experiment,) if experiment else ())

    def run(self, run_id: str) -> RunRecord:
        df = self.query("SELECT run_id, project, experiment, strategy_id, status, purpose, is_lockbox FROM runs"
                        " WHERE run_id = ?", (run_id,))
        if df.is_empty():
            raise KeyError(run_id)
        r = df.row(0, named=True)
        return RunRecord(**{**r, "is_lockbox": bool(r["is_lockbox"])})

    def metrics(self, run_id: str) -> pl.DataFrame:
        return self.query("SELECT fold, label, name, value FROM metrics WHERE run_id = ? ORDER BY fold, name",
                          (run_id,))

    def configs(self, run_id: str) -> pl.DataFrame:
        return self.query("SELECT role, typeid, config_hash, config_json FROM run_configs WHERE run_id = ?"
                          " ORDER BY role", (run_id,))

    def artifacts(self, run_id: str) -> pl.DataFrame:
        return self.query("SELECT symbol, role, kind, artifact_key, status FROM run_artifacts WHERE run_id = ?"
                          " ORDER BY symbol, role", (run_id,))

    def trials(self) -> pl.DataFrame:
        """ Trial runs (not controls, not lockbox): run_id, status, trades_hash, overall daily Sharpe. """
        return self.query("""
            SELECT r.run_id, r.status, r.trades_hash,
                   MAX(CASE WHEN m.name='sharpe_daily' THEN m.value END) AS sharpe_daily
            FROM runs r LEFT JOIN metrics m ON m.run_id = r.run_id AND m.fold IS NULL
            WHERE r.purpose = 'trial' AND r.is_lockbox = 0
            GROUP BY r.run_id""")


def group_trials(project_paths) -> pl.DataFrame:
    """ Trials of every project in the group (each project's experiments.db), with `project`. """
    group_dir = project_paths.root.parent
    frames = []
    for db in sorted(group_dir.glob("*/experiments.db")):
        t = Registry(db).trials()
        if t.height:
            frames.append(t.with_columns(pl.lit(db.parent.name).alias("project")))
    if not frames:
        return pl.DataFrame(schema={"run_id": pl.String, "status": pl.String, "trades_hash": pl.String,
                                    "sharpe_daily": pl.Float64, "project": pl.String})
    return pl.concat(frames, how="diagonal_relaxed")
