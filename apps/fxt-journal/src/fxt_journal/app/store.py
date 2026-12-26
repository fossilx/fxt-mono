"""Session storage (spec 05 §2). No Qt.

`SessionData` is the in-memory working copy of an open session. A store persists every change
as it happens (write-through), so closing the app mid-analysis loses nothing.

- `MemoryStore`: nothing on disk (tests, demos).
- `SqliteStore`: one SQLite file per session in a sessions folder (`<data dir>/sessions/*.fxj`).
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from ..core.model import OrderMode, Period, PeriodStatus, TimeRange
from ..core.notes import extract_tags
from ..core.pages import PeriodPages
from ..core.strategy import PanelRow, Strategy, build_pages

SCHEMA_VERSION = 6          # 2: page_progress, ui_state; 3: settings; 4: address_bookmarks; 5: meta "source"; 6: inputs, session_log (added on open;
                            # older files upgrade in place)
SESSION_SUFFIX = ".fxj"

NoteKey = tuple[str, str, str]          # (period_id | "", row_id | "", phase | "")  ("","","") = session notes


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RowLayout(BaseModel):
    height: int | None = None
    collapsed: bool = False
    notes_collapsed: bool = False
    analysis_collapsed: bool = False


class NoteRecord(BaseModel):
    text: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    edited_after_reveal_at: datetime | None = None


class PageProgress(BaseModel):
    """Where the user is within a period (spec 06): the open page and the pages seen."""
    current: str | None = None
    visited: list[str] = []


class Bookmark(BaseModel):
    """A saved address (spec 07), relative to the session: `fxt:/<period>/<page>?hl=…`."""
    id: int
    address: str
    period_id: str                       # parsed from the address, for grouping
    label: str = ""
    created_at: datetime


class SessionSummary(BaseModel):
    id: str
    path: str | None
    name: str
    strategy_id: str
    strategy_name: str
    summary: str
    order_mode: OrderMode
    seed: int
    total: int
    completed: int
    bookmarks: int
    created_at: datetime
    opened_at: datetime | None
    slug: str = ""
    error: str | None = None             # set when a file can't be read


@dataclass
class SessionData:
    id: str
    name: str
    strategy: Strategy
    strategy_version: int                 # version stored in the session (may differ from code)
    params: BaseModel
    order_mode: OrderMode
    seed: int
    periods: dict[str, Period]
    order: list[str]
    pages: dict[str, PeriodPages]          # rebuilt from the strategy on open, never stored
    status: dict[str, PeriodStatus]
    panel_state: dict[tuple[str, str, str], dict] = field(default_factory=dict)
    panel_settings: dict[tuple[str, str], dict] = field(default_factory=dict)
    layout: dict[str, RowLayout] = field(default_factory=dict)
    notes: dict[NoteKey, NoteRecord] = field(default_factory=dict)
    bookmarks: dict[int, Bookmark] = field(default_factory=dict)       # by bookmark id
    page_progress: dict[str, PageProgress] = field(default_factory=dict)
    ui: dict[str, Any] = field(default_factory=dict)        # session-wide UI state (sidebar, sections)
    settings: dict[str, dict[str, Any]] = field(default_factory=dict)   # session-scope setting overrides by section
    table_cache: dict[tuple[str, str, str], Any] = field(default_factory=dict)   # computed tables (not stored)
    created_at: datetime = field(default_factory=utcnow)
    opened_at: datetime | None = None
    path: Path | None = None
    summary_text: str = ""
    slug: str = ""                          # address name (spec 07); the file name for SqliteStore
    # data source snapshot (spec 31): {slug, type, params, name}; files before v5 used synthetic data
    source: dict[str, Any] = field(default_factory=lambda: dict(SYNTHETIC_SNAPSHOT))
    inputs: dict[str, dict[str, str]] = field(default_factory=dict)    # period -> {input key: value}
    log: list[LogEntry] = field(default_factory=list)                 # change log, oldest first

    def rows_of(self, period_id: str) -> list[PanelRow]:
        return self.pages[period_id].all_rows()

    def tag_counts(self) -> dict[str, tuple[str, int]]:
        out: dict[str, tuple[str, int]] = {}
        for note in self.notes.values():
            for key, display in extract_tags(note.text):
                d, n = out.get(key, (display, 0))
                out[key] = (d, n + 1)
        return out


class LogEntry(BaseModel):
    """One change to a session (spec 21): a session-scope setting, the name, the address name, the source."""

    at: datetime
    kind: str                     # "setting" | "name" | "slug" | "source"
    key: str                      # "<section>/<key>" for settings
    old: Any = None
    new: Any = None


SYNTHETIC_SNAPSHOT = {"slug": "synthetic", "type": "synthetic", "params": {}, "name": "Synthetic data"}


class SessionStore(Protocol):
    def create(self, s: SessionData) -> None: ...
    def summaries(self) -> list[SessionSummary]: ...
    def load(self, ref: str, strategies: dict[str, type[Strategy]]) -> SessionData: ...
    def close(self, s: SessionData) -> None: ...
    def delete(self, ref: str) -> None: ...
    def set_name(self, s: SessionData) -> None: ...
    def set_status(self, s: SessionData, period_id: str) -> None: ...
    def put_panel_state(self, s: SessionData, key: tuple[str, str, str]) -> None: ...
    def put_panel_settings(self, s: SessionData, key: tuple[str, str]) -> None: ...
    def put_layout(self, s: SessionData, row_id: str) -> None: ...
    def put_note(self, s: SessionData, key: NoteKey) -> None: ...
    def put_bookmark(self, s: SessionData, bookmark_id: int) -> None: ...
    def delete_bookmark(self, s: SessionData, bookmark_id: int) -> None: ...
    def slug_taken(self, slug: str) -> bool: ...
    def set_slug(self, s: SessionData, slug: str) -> None: ...
    def put_page_progress(self, s: SessionData, period_id: str) -> None: ...
    def put_ui(self, s: SessionData, key: str) -> None: ...
    def put_settings(self, s: SessionData, section: str) -> None: ...
    def set_source(self, s: SessionData) -> None: ...
    def put_input(self, s: SessionData, period_id: str, key: str) -> None: ...
    def put_log(self, s: SessionData, entry: LogEntry) -> None: ...


def summarize(s: SessionData) -> SessionSummary:
    return SessionSummary(
        id=s.id, path=str(s.path) if s.path else None, name=s.name, strategy_id=s.strategy.id,
        strategy_name=s.strategy.name, summary=s.summary_text, order_mode=s.order_mode, seed=s.seed,
        total=len(s.order), completed=sum(1 for v in s.status.values() if v is PeriodStatus.COMPLETE),
        bookmarks=len(s.bookmarks), created_at=s.created_at, opened_at=s.opened_at, slug=s.slug,
    )


# --------------------------------------------------------------------------- memory

class MemoryStore:
    """Keeps sessions in memory only. `ref` is the session id."""

    def __init__(self) -> None:
        self.sessions: dict[str, SessionData] = {}

    def create(self, s: SessionData) -> None:
        self.sessions[s.id] = s

    def summaries(self) -> list[SessionSummary]:
        return [summarize(s) for s in self.sessions.values()]

    def load(self, ref: str, strategies: dict[str, type[Strategy]]) -> SessionData:
        return self.sessions[ref]

    def close(self, s: SessionData) -> None:
        pass

    def delete(self, ref: str) -> None:
        self.sessions.pop(ref, None)

    def slug_taken(self, slug: str) -> bool:
        return any(s.slug == slug for s in self.sessions.values())

    def set_slug(self, s: SessionData, slug: str) -> None:
        s.slug = slug

    def __getattr__(self, name: str):     # put_* / set_* / delete_bookmark: nothing to persist
        if name.startswith(("put_", "set_", "delete_")):
            return lambda *a, **k: None
        raise AttributeError(name)


# --------------------------------------------------------------------------- sqlite

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS periods (
    id TEXT PRIMARY KEY,
    strategy_index INTEGER NOT NULL,
    serve_index INTEGER NOT NULL,
    label TEXT NOT NULL,
    analysis_start TEXT NOT NULL,
    analysis_end TEXT NOT NULL,
    reveal_end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    status_at TEXT
);
CREATE TABLE IF NOT EXISTS panel_state (
    period_id TEXT NOT NULL, row_id TEXT NOT NULL, side TEXT NOT NULL,
    state TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (period_id, row_id, side)
);
CREATE TABLE IF NOT EXISTS panel_settings (
    row_id TEXT NOT NULL, side TEXT NOT NULL, settings TEXT NOT NULL,
    PRIMARY KEY (row_id, side)
);
CREATE TABLE IF NOT EXISTS layout (row_id TEXT PRIMARY KEY, layout TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    period_id TEXT NOT NULL DEFAULT '',     -- '' = session notes
    row_id TEXT NOT NULL DEFAULT '',        -- '' = period notes
    phase TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    edited_after_reveal_at TEXT,
    UNIQUE (period_id, row_id, phase)
);
CREATE TABLE IF NOT EXISTS note_tags (
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    display TEXT NOT NULL,
    PRIMARY KEY (note_id, tag)
);
CREATE INDEX IF NOT EXISTS note_tags_tag ON note_tags(tag);
CREATE TABLE IF NOT EXISTS bookmarks (
    period_id TEXT PRIMARY KEY, label TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);                                                          -- before v4; migrated to address_bookmarks
CREATE TABLE IF NOT EXISTS address_bookmarks (
    id INTEGER PRIMARY KEY, address TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS page_progress (
    period_id TEXT PRIMARY KEY, current TEXT, visited TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS ui_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (section TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inputs (                         -- row calls per period (spec 21)
    period_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (period_id, key)
);
CREATE TABLE IF NOT EXISTS session_log (                    -- changes to the session (spec 21)
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
    old TEXT, new TEXT
);
"""


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def _slug(name: str) -> str:
    keep = "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")
    while "--" in keep:
        keep = keep.replace("--", "-")
    return keep[:48] or "session"


def _bookmark_period(address: str) -> str:
    from ..core.address import AddressError, parse_address
    try:
        return parse_address(address).period or ""
    except AddressError:
        return ""


def _strategy_plugin(strategy_id: str) -> dict[str, str] | None:
    """Which plugin (id, version) provides a strategy, recorded in the session (spec 60)."""
    from ..plugins import load_plugins
    mgr = load_plugins()
    pid = mgr.strategy_plugin.get(strategy_id)
    st = mgr.status.get(pid) if pid else None
    return {"id": pid, "version": st.version} if st else None


def _missing_strategy_message(meta: dict) -> str:
    from ..plugins import load_plugins
    plugin = meta.get("strategy_plugin") or {}
    sid = meta["strategy_id"]
    if not plugin:
        return f"strategy '{sid}' is not installed"
    st = load_plugins().status.get(plugin["id"])
    why = "it isn't installed" if st is None else f"it is {st.state}" + (f": {st.reason}" if st.reason else "")
    return (f"this session needs the plugin '{plugin['id']}' (version {plugin['version']} created it) "
            f"for strategy '{sid}', but {why}")


class SqliteStore:
    """One SQLite file per session. `ref` is the file path."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._conns: dict[str, sqlite3.Connection] = {}
        self.warnings: list[str] = []

    # ----------------------------------------------------------- connections

    def _connect(self, path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(str(path), isolation_level=None)     # autocommit: every write lands now
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _conn(self, s: SessionData) -> sqlite3.Connection:
        if s.id not in self._conns:
            assert s.path is not None
            self._conns[s.id] = self._connect(s.path)
        return self._conns[s.id]

    def close(self, s: SessionData) -> None:
        conn = self._conns.pop(s.id, None)
        if conn:
            conn.close()

    # ----------------------------------------------------------- create / list / load

    def _new_path(self, name: str) -> Path:
        base = _slug(name)
        path = self.folder / f"{base}{SESSION_SUFFIX}"
        n = 2
        while path.exists():
            path = self.folder / f"{base}-{n}{SESSION_SUFFIX}"
            n += 1
        return path

    def slug_taken(self, slug: str) -> bool:
        return (self.folder / f"{slug}{SESSION_SUFFIX}").exists()

    def create(self, s: SessionData) -> None:
        if s.slug:
            if self.slug_taken(s.slug):
                raise ValueError(f"a session named '{s.slug}' already exists")
            s.path = self.folder / f"{s.slug}{SESSION_SUFFIX}"
        else:
            s.path = self._new_path(s.name)
            s.slug = s.path.stem
        conn = self._conn(s)
        conn.executescript(_DDL)
        meta = {
            "schema_version": SCHEMA_VERSION, "id": s.id, "name": s.name,
            "strategy_id": s.strategy.id, "strategy_name": s.strategy.name,
            "strategy_version": s.strategy_version, "params": s.params.model_dump(mode="json"),
            "params_hash": _params_hash(s.params), "summary": s.summary_text,
            "order_mode": s.order_mode.value, "seed": s.seed,
            "created_at": _iso(s.created_at), "opened_at": _iso(s.opened_at),
            "strategy_plugin": _strategy_plugin(s.strategy.id),
            "source": s.source,
        }
        with conn:
            conn.execute("BEGIN")
            conn.executemany("INSERT INTO meta(key, value) VALUES (?, ?)",
                             [(k, json.dumps(v)) for k, v in meta.items()])
            strategy_order = list(s.periods)
            conn.executemany(
                "INSERT INTO periods(id, strategy_index, serve_index, label, analysis_start, analysis_end, "
                "reveal_end, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(pid, strategy_order.index(pid), i, p.label, _iso(p.analysis.start), _iso(p.analysis.end),
                  _iso(p.reveal.end), s.status[pid].value)
                 for i, pid in enumerate(s.order) for p in [s.periods[pid]]])
            conn.execute("COMMIT")

    def _read_meta(self, conn: sqlite3.Connection) -> dict[str, Any]:
        return {k: json.loads(v) for k, v in conn.execute("SELECT key, value FROM meta")}

    def summaries(self) -> list[SessionSummary]:
        out = []
        for path in sorted(self.folder.glob(f"*{SESSION_SUFFIX}")):
            try:
                conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
                try:
                    m = self._read_meta(conn)
                    total, completed = conn.execute(
                        "SELECT COUNT(*), SUM(status = 'complete') FROM periods").fetchone()
                    try:
                        bookmarks = conn.execute("SELECT COUNT(*) FROM address_bookmarks").fetchone()[0]
                    except sqlite3.OperationalError:          # before v4
                        bookmarks = conn.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0]
                finally:
                    conn.close()
                out.append(SessionSummary(
                    id=m["id"], path=str(path), name=m["name"], strategy_id=m["strategy_id"],
                    strategy_name=m.get("strategy_name", m["strategy_id"]), summary=m.get("summary", ""),
                    order_mode=OrderMode(m["order_mode"]), seed=m["seed"], total=total or 0,
                    completed=completed or 0, bookmarks=bookmarks, created_at=_dt(m["created_at"]),
                    opened_at=_dt(m.get("opened_at")), slug=path.stem,
                ))
            except Exception as exc:          # unreadable files are listed with an error, never fatal
                out.append(SessionSummary(
                    id=str(path), path=str(path), name=path.stem, strategy_id="", strategy_name="",
                    summary="", order_mode=OrderMode.IN_ORDER, seed=0, total=0, completed=0, bookmarks=0,
                    created_at=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc), opened_at=None,
                    slug=path.stem,
                    error=f"can't read this file: {exc}"))
        return out

    def load(self, ref: str, strategies: dict[str, type[Strategy]]) -> SessionData:
        path = Path(ref)
        conn = self._connect(path)
        try:
            m = self._read_meta(conn)
            if m.get("schema_version", 0) > SCHEMA_VERSION:
                raise ValueError("this session was saved by a newer version of fxt-journal")
            if m.get("schema_version", 0) < SCHEMA_VERSION:       # additive upgrade: new tables only
                conn.executescript(_DDL)
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
                             (json.dumps(SCHEMA_VERSION),))
            cls = strategies.get(m["strategy_id"])
            if cls is None:
                raise KeyError(_missing_strategy_message(m))
            strategy = cls()
            params = cls.Params.model_validate(m["params"])
            periods: dict[str, Period] = {}
            order: list[str] = []
            status: dict[str, PeriodStatus] = {}
            for pid, label, a0, a1, r1, st in conn.execute(
                    "SELECT id, label, analysis_start, analysis_end, reveal_end, status FROM periods "
                    "ORDER BY strategy_index"):
                periods[pid] = Period(id=pid, label=label, analysis=TimeRange(start=_dt(a0), end=_dt(a1)),
                                      reveal=TimeRange(start=_dt(a1), end=_dt(r1)))
                status[pid] = PeriodStatus(st)
            order = [r[0] for r in conn.execute("SELECT id FROM periods ORDER BY serve_index")]
            s = SessionData(
                id=m["id"], name=m["name"], strategy=strategy, strategy_version=m["strategy_version"],
                params=params, order_mode=OrderMode(m["order_mode"]), seed=m["seed"],
                periods=periods, order=order, pages={pid: build_pages(strategy, params, p) for pid, p in periods.items()},
                status=status, created_at=_dt(m["created_at"]), opened_at=utcnow(), path=path,
                summary_text=m.get("summary", ""), slug=path.stem,
                source=m.get("source") or dict(SYNTHETIC_SNAPSHOT),
            )
            for pid, rid, side, state in conn.execute("SELECT period_id, row_id, side, state FROM panel_state"):
                s.panel_state[(pid, rid, side)] = json.loads(state)
            for rid, side, settings in conn.execute("SELECT row_id, side, settings FROM panel_settings"):
                s.panel_settings[(rid, side)] = json.loads(settings)
            for rid, layout in conn.execute("SELECT row_id, layout FROM layout"):
                s.layout[rid] = RowLayout.model_validate_json(layout)
            for pid, rid, phase, text, c, u, e in conn.execute(
                    "SELECT period_id, row_id, phase, text, created_at, updated_at, edited_after_reveal_at FROM notes"):
                s.notes[(pid, rid, phase)] = NoteRecord(text=text, created_at=_dt(c), updated_at=_dt(u),
                                                        edited_after_reveal_at=_dt(e))
            old = conn.execute("SELECT period_id, label, created_at FROM bookmarks").fetchall()
            if old:                                   # v3 period bookmarks become addresses (spec 07)
                with conn:
                    n = conn.execute("SELECT COALESCE(MAX(id), 0) FROM address_bookmarks").fetchone()[0]
                    conn.executemany(
                        "INSERT INTO address_bookmarks(id, address, label, created_at) VALUES (?, ?, ?, ?)",
                        [(n + i + 1, f"fxt:/{pid}", label, c) for i, (pid, label, c) in enumerate(old)])
                    conn.execute("DELETE FROM bookmarks")
            for bid, address, label, c in conn.execute(
                    "SELECT id, address, label, created_at FROM address_bookmarks ORDER BY id"):
                s.bookmarks[bid] = Bookmark(id=bid, address=address, period_id=_bookmark_period(address),
                                            label=label, created_at=_dt(c))
            for pid, current, visited in conn.execute("SELECT period_id, current, visited FROM page_progress"):
                s.page_progress[pid] = PageProgress(current=current, visited=json.loads(visited))
            for key, value in conn.execute("SELECT key, value FROM ui_state"):
                s.ui[key] = json.loads(value)
            for section, value in conn.execute("SELECT section, value FROM settings"):
                s.settings[section] = json.loads(value)
            for pid, key, value in conn.execute("SELECT period_id, key, value FROM inputs"):
                s.inputs.setdefault(pid, {})[key] = value
            for at, kind, key, old, new in conn.execute("SELECT at, kind, key, old, new FROM session_log ORDER BY id"):
                s.log.append(LogEntry(at=_dt(at), kind=kind, key=key, old=json.loads(old) if old else None,
                                      new=json.loads(new) if new else None))
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('opened_at', ?)",
                         (json.dumps(_iso(s.opened_at)),))
        except Exception:
            conn.close()
            raise
        self._conns[s.id] = conn
        return s

    def delete(self, ref: str) -> None:
        """Move a session file to the sessions folder's .trash (never erased)."""
        path = Path(ref)
        for sid, conn in list(self._conns.items()):
            if Path(conn.execute("PRAGMA database_list").fetchone()[2]) == path.resolve():
                conn.close()
                del self._conns[sid]
        trash = self.folder / ".trash"
        trash.mkdir(exist_ok=True)
        target = trash / f"{path.stem}-{utcnow():%Y%m%d-%H%M%S}{path.suffix}"
        shutil.move(str(path), target)

    # ----------------------------------------------------------- write-through

    def _meta(self, s: SessionData, key: str, value: Any) -> None:
        self._conn(s).execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def set_name(self, s: SessionData) -> None:
        self._meta(s, "name", s.name)

    def set_source(self, s: SessionData) -> None:
        self._meta(s, "source", s.source)

    def set_status(self, s: SessionData, period_id: str) -> None:
        self._conn(s).execute("UPDATE periods SET status = ?, status_at = ? WHERE id = ?",
                              (s.status[period_id].value, _iso(utcnow()), period_id))

    def put_panel_state(self, s: SessionData, key: tuple[str, str, str]) -> None:
        self._conn(s).execute(
            "INSERT OR REPLACE INTO panel_state(period_id, row_id, side, state, updated_at) VALUES (?, ?, ?, ?, ?)",
            (*key, json.dumps(s.panel_state[key]), _iso(utcnow())))

    def put_panel_settings(self, s: SessionData, key: tuple[str, str]) -> None:
        self._conn(s).execute("INSERT OR REPLACE INTO panel_settings(row_id, side, settings) VALUES (?, ?, ?)",
                              (*key, json.dumps(s.panel_settings[key])))

    def put_page_progress(self, s: SessionData, period_id: str) -> None:
        pp = s.page_progress[period_id]
        self._conn(s).execute("INSERT OR REPLACE INTO page_progress(period_id, current, visited) VALUES (?, ?, ?)",
                              (period_id, pp.current, json.dumps(pp.visited)))

    def put_ui(self, s: SessionData, key: str) -> None:
        self._conn(s).execute("INSERT OR REPLACE INTO ui_state(key, value) VALUES (?, ?)",
                              (key, json.dumps(s.ui[key])))

    def put_input(self, s: SessionData, period_id: str, key: str) -> None:
        value = s.inputs.get(period_id, {}).get(key)
        if value is None:
            self._conn(s).execute("DELETE FROM inputs WHERE period_id = ? AND key = ?", (period_id, key))
        else:
            self._conn(s).execute("INSERT OR REPLACE INTO inputs(period_id, key, value, updated_at) VALUES (?, ?, ?, ?)",
                                  (period_id, key, value, _iso(datetime.now(timezone.utc))))

    def put_log(self, s: SessionData, entry: LogEntry) -> None:
        self._conn(s).execute("INSERT INTO session_log(at, kind, key, old, new) VALUES (?, ?, ?, ?, ?)",
                              (_iso(entry.at), entry.kind, entry.key,
                               None if entry.old is None else json.dumps(entry.old),
                               None if entry.new is None else json.dumps(entry.new)))

    def put_settings(self, s: SessionData, section: str) -> None:
        if s.settings.get(section):
            self._conn(s).execute("INSERT OR REPLACE INTO settings(section, value) VALUES (?, ?)",
                                  (section, json.dumps(s.settings[section])))
        else:
            self._conn(s).execute("DELETE FROM settings WHERE section = ?", (section,))

    def put_layout(self, s: SessionData, row_id: str) -> None:
        self._conn(s).execute("INSERT OR REPLACE INTO layout(row_id, layout) VALUES (?, ?)",
                              (row_id, s.layout[row_id].model_dump_json()))

    def put_note(self, s: SessionData, key: NoteKey) -> None:
        note = s.notes[key]
        conn = self._conn(s)
        conn.execute("BEGIN")
        try:
            conn.execute(
                "INSERT INTO notes(period_id, row_id, phase, text, created_at, updated_at, edited_after_reveal_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(period_id, row_id, phase) DO UPDATE SET "
                "text = excluded.text, updated_at = excluded.updated_at, "
                "edited_after_reveal_at = excluded.edited_after_reveal_at",
                (*key, note.text, _iso(note.created_at), _iso(note.updated_at), _iso(note.edited_after_reveal_at)))
            note_id = conn.execute("SELECT id FROM notes WHERE period_id = ? AND row_id = ? AND phase = ?",
                                   key).fetchone()[0]
            conn.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
            conn.executemany("INSERT INTO note_tags(note_id, tag, display) VALUES (?, ?, ?)",
                             [(note_id, t, d) for t, d in extract_tags(note.text)])
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

    def set_slug(self, s: SessionData, slug: str) -> None:
        """Rename the session file (the slug is its name)."""
        if self.slug_taken(slug):
            raise ValueError(f"a session named '{slug}' already exists")
        assert s.path is not None
        self.close(s)
        target = self.folder / f"{slug}{SESSION_SUFFIX}"
        s.path.rename(target)
        s.path = target
        s.slug = slug

    def put_bookmark(self, s: SessionData, bookmark_id: int) -> None:
        b = s.bookmarks[bookmark_id]
        self._conn(s).execute(
            "INSERT OR REPLACE INTO address_bookmarks(id, address, label, created_at) VALUES (?, ?, ?, ?)",
            (b.id, b.address, b.label, _iso(b.created_at)))

    def delete_bookmark(self, s: SessionData, bookmark_id: int) -> None:
        self._conn(s).execute("DELETE FROM address_bookmarks WHERE id = ?", (bookmark_id,))

    # ----------------------------------------------------------- queries

    def tag_counts(self, s: SessionData) -> list[tuple[str, str, int]]:
        return list(self._conn(s).execute(
            "SELECT tag, MIN(display), COUNT(*) FROM note_tags GROUP BY tag ORDER BY COUNT(*) DESC, tag"))


def _params_hash(params: BaseModel) -> str:
    import hashlib
    blob = json.dumps(params.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
