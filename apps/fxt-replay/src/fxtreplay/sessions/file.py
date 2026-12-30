"""A session on disk: one SQLite file, written as things happen. Knows nothing about prices or fills."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from ..trading import Event
from .spec import SessionSpec, symbol_id

SCHEMA = 2
SUFFIX = ".fxr"
_TABLES = """
CREATE TABLE meta    (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE events  (seq INTEGER PRIMARY KEY, time INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE rewinds (id INTEGER PRIMARY KEY, left_at INTEGER NOT NULL, went_to INTEGER NOT NULL, done_at INTEGER NOT NULL);
CREATE TABLE undone  (rewind INTEGER NOT NULL REFERENCES rewinds, seq INTEGER NOT NULL, body TEXT NOT NULL,
                      PRIMARY KEY (rewind, seq)) WITHOUT ROWID;
"""


class SessionError(Exception):
    """A session can't be opened or created. The message is for the user."""


@dataclass(frozen=True, slots=True)
class Undone:
    """What one rewind took back. Times are the session's clock, UTC milliseconds."""

    left_at: int
    went_to: int
    events: tuple[Event, ...]


class SessionFile:
    def __init__(self, path: Path, db: sqlite3.Connection):
        """Use create() or open()."""
        self.path = path
        self._db = db
        self._saved: dict[int, Event] = {e.seq: e for e in self.events()}

    # ------------------------------------------------------------------ opening

    @classmethod
    def create(cls, path: Path, spec: SessionSpec) -> SessionFile:
        if path.exists():
            raise SessionError(f"{path.name} already exists.")
        path.parent.mkdir(parents=True, exist_ok=True)
        db = _connect(path)
        with db:
            db.executescript(f"BEGIN; {_TABLES} PRAGMA user_version = {SCHEMA}; COMMIT;")
            db.executemany("INSERT INTO meta VALUES (?, ?)", [
                ("spec", spec.model_dump_json()), ("clock", str(spec.start * 1000)), ("next_id", "1")])
        return cls(path, db)

    @classmethod
    def open(cls, path: Path) -> SessionFile:
        if not path.exists():
            raise SessionError(f"{path.name} doesn't exist.")
        db = _connect(path)
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA:
                raise SessionError(f"{path.name} was made by a newer version of the app.")
            if version < 1:
                raise SessionError(f"{path.name} isn't a session file.")
            if version < 2:
                with db:
                    db.execute("BEGIN")
                    _name_sources(db)
                    db.execute("PRAGMA user_version = 2")
            file = cls(path, db)
            _ = file.spec                                       # must be readable
            return file
        except sqlite3.OperationalError as exc:
            db.close()
            if "locked" in str(exc):
                raise SessionError(f"{path.name} is open in another window.") from None
            raise SessionError(f"{path.name} can't be read: {exc}") from exc
        except (sqlite3.DatabaseError, ValidationError, KeyError, ValueError) as exc:
            db.close()
            raise SessionError(f"{path.name} is damaged: {str(exc).splitlines()[0]}") from exc
        except SessionError:
            db.close()
            raise

    def close(self) -> None:
        self._db.close()

    # ------------------------------------------------------------------ reading

    def _get(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    @property
    def spec(self) -> SessionSpec:
        return SessionSpec.model_validate_json(self._get("spec") or "")

    @property
    def clock(self) -> int:
        """Where the replay stands, UTC milliseconds."""
        return int(self._get("clock") or 0)

    @property
    def next_id(self) -> int:
        return int(self._get("next_id") or 1)

    @property
    def layout(self) -> str | None:
        """The charts as fxt-charts saved them."""
        return self._get("layout")

    def events(self) -> list[Event]:
        return [Event.from_json(json.loads(b)) for b, in self._db.execute("SELECT body FROM events ORDER BY seq")]

    def undone(self) -> list[Undone]:
        """Everything that was ever rewound, oldest first."""
        out = []
        for id, left, went in self._db.execute("SELECT id, left_at, went_to FROM rewinds ORDER BY id").fetchall():
            rows = self._db.execute("SELECT body FROM undone WHERE rewind = ? ORDER BY seq", (id,))
            out.append(Undone(left, went, tuple(Event.from_json(json.loads(b)) for b, in rows)))
        return out

    # ------------------------------------------------------------------ writing

    def _set(self, **values: object) -> None:
        self._db.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", [(k, str(v)) for k, v in values.items()])

    def save_spec(self, spec: SessionSpec) -> None:
        with self._db:
            self._set(spec=spec.model_dump_json())

    def save_layout(self, layout: str) -> None:
        with self._db:
            self._set(layout=layout)

    def save_clock(self, clock: int) -> None:
        with self._db:
            self._set(clock=clock)

    def save(self, clock: int, events: Iterable[Event], next_id: int, undone: Sequence[Event] = (),
             left_at: int = 0) -> None:
        """Make the file match. `undone` are events a rewind from `left_at` to `clock` just took back."""
        now = {e.seq: e for e in events}
        changed = [e for e in now.values() if self._saved.get(e.seq) is not e]
        with self._db:                                          # all of it or nothing
            self._db.executemany("DELETE FROM events WHERE seq = ?", [(s,) for s in self._saved if s not in now])
            self._db.executemany("INSERT OR REPLACE INTO events VALUES (?, ?, ?)",
                                 [(e.seq, e.time, _json(e)) for e in changed])
            if undone:
                cursor = self._db.execute("INSERT INTO rewinds (left_at, went_to, done_at) VALUES (?, ?, ?)",
                                          (left_at, clock, int(time.time())))
                self._db.executemany("INSERT INTO undone VALUES (?, ?, ?)",
                                     [(cursor.lastrowid, e.seq, _json(e)) for e in undone])
            self._set(clock=clock, next_id=next_id)
        self._saved = now


def _name_sources(db: sqlite3.Connection) -> None:
    """Version 1 had one source and wrote "EURUSD"; now it is "lake:EURUSD". The charts' layout, which may
    name symbols without their source, is understood by fxt-charts."""
    spec = json.loads(db.execute("SELECT value FROM meta WHERE key = 'spec'").fetchone()[0])
    source = spec.pop("source")
    spec["trading"] = {"source": source}
    for chart in spec["charts"]:
        chart["symbol"] = symbol_id(source["id"], chart["symbol"])
    db.execute("UPDATE meta SET value = ? WHERE key = 'spec'", (json.dumps(spec),))
    for table in ("events", "undone"):
        db.execute(f"""UPDATE {table} SET body = json_set(body, '$.new.symbol', ? || (body ->> '$.new.symbol'))
                       WHERE body ->> '$.new.symbol' IS NOT NULL""", (symbol_id(source["id"], ""),))


def _json(event: Event) -> str:
    return json.dumps(event.to_json(), separators=(",", ":"))


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=0.2)
    try:
        # One window per session: two would overwrite each other's trades.
        db.execute("PRAGMA locking_mode = EXCLUSIVE")
        db.execute("PRAGMA journal_mode = WAL")                 # cheap enough to save on every step
        db.execute("PRAGMA synchronous = NORMAL")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")                           # takes the lock now, not at the first save
        db.commit()
    except sqlite3.DatabaseError as exc:
        db.close()
        if "locked" in str(exc):
            raise SessionError(f"{path.name} is open in another window.") from None
        raise SessionError(f"{path.name} isn't a session file.") from exc
    return db
