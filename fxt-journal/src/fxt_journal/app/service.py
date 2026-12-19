"""JournalService: the use-case API every front end calls (spec 40). No Qt.

Sessions are persisted by a store (`app/store.py`): `SqliteStore` writes every change to the
session's file as it happens; `MemoryStore` keeps nothing on disk.
Visibility and navigation rules are enforced here, never in a front end.
"""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from datetime import datetime, timezone
from typing import Any

import polars as pl
from pydantic import BaseModel

from ..core.data import BarSource, DataView, Interval, VisibilityViolation
from ..core.model import OrderMode, Period, PeriodStatus, Phase, Side
from ..core.address import (SLUG_PATTERN, Address, AddressError, Highlight, parse_any, parse_address, slugify)
from ..core.address import address_link as period_link_for
from ..core.links import extract_links, period_link, pin_link
from ..core.notes import extract_tags
from ..core.instruments import pip_size
from ..core.periods import fx_bar_times
from ..core.panels import (MAX_ROW_HEIGHT, MIN_ROW_HEIGHT, PANEL_TYPES, STRATEGY_OWNED_CHART_KEYS, ChartState,
                           TableData, TableState, row_default_height)
from ..core.rows import RowCall
from ..core.pages import OTHER, REVEAL, SUMMARY, PeriodPages
from ..core.strategy import (PageContext, PanelRow, Strategy, StrategyValidationError, build_pages, load_strategies,
                             run_compute, validate_session)
from ..settings.schema import Scope, SectionInfo, describe, validate_value
from ..sources import SourceError, SourceRegistry
from .plugin_settings import (MemoryUserSettings, SettingsSectionView, UserSettings, collect_sections, section_view,
                              strategy_section_id)
from .store import (Bookmark, LogEntry, MemoryStore, NoteKey, NoteRecord, PageProgress, RowLayout, SessionData,
                    SessionStore, SessionSummary, summarize, utcnow)


# --------------------------------------------------------------------------- DTOs

class StrategyInfo(BaseModel):
    id: str
    name: str
    description: str
    version: int
    params_schema: dict[str, Any]
    params_defaults: dict[str, Any]


class SourceProblem(BaseModel):
    level: str                           # "warning" (instance changed) | "error" (no data)
    message: str
    changes: list[str] = []


class SessionInfo(BaseModel):
    id: str
    name: str
    strategy_id: str
    strategy_name: str
    summary: str
    order_mode: OrderMode
    seed: int
    total: int
    completed: int
    bookmarks: int
    current_period_id: str | None
    path: str | None = None
    slug: str = ""
    strategy_changed: bool = False       # the strategy's code version differs from the session's
    source_slug: str = "synthetic"       # data source instance (spec 31)
    source_name: str = ""
    source_problem: SourceProblem | None = None


class SourceView(BaseModel):
    slug: str
    name: str
    type: str
    type_name: str
    origin: str                          # "builtin" | "preset" | "user"
    summary: str
    params: dict[str, Any]
    secret_fields: list[str]
    secrets_set: list[str]               # secret fields that have a stored value
    is_default: bool
    available: bool                      # its type is loaded


class BookmarkInfo(BaseModel):
    id: int
    address: str                     # relative (fxt:/…), as stored
    absolute: str                    # fxt://<slug>/…
    period_id: str
    label: str
    period_label: str
    position: int
    status: PeriodStatus


class ResolvedAddress(BaseModel):
    """An address checked against the session (spec 07). Front ends navigate from this."""
    session: str                     # slug of the session it belongs to
    open_session: str | None = None  # another session's store ref: open it, then resolve again
    period_id: str | None = None
    page: str | None = None          # None: the period's current page
    highlights: list[dict[str, Any]] = []   # Highlight fields + "raw" (canonical target text)
    absolute: str = ""
    relative: str = ""
    warnings: list[str] = []

class TagInfo(BaseModel):
    tag: str
    display: str
    count: int


class TagHit(BaseModel):
    period_id: str | None            # None = session notes
    period_label: str | None
    row_id: str | None               # None = period-level note
    phase: str | None
    snippet: str                     # the line with the tag, trimmed


def _snippet(text: str, tag: str, width: int = 140) -> str:
    for line in text.splitlines():
        if ("#" + tag) in line.lower():
            line = line.strip()
            return line if len(line) <= width else line[: width - 1] + "…"
    return ""


class LinkTarget(BaseModel):
    """A period a note may link to (spec 50, eligibility rule)."""
    period_id: str
    label: str
    status: PeriodStatus
    position: int                    # in serving order, 1-based
    bookmarked: bool
    bookmark_label: str
    markdown: str                    # the link to insert


class LinkTargetPart(BaseModel):
    """A page or row inside a period, for the second step of the `[[` picker."""
    id: str
    title: str
    kind: str                        # "page" | "row"
    page_title: str
    markdown: str


class PinLink(BaseModel):
    markdown: str
    label: str


class BacklinkHit(BaseModel):
    period_id: str | None            # where the linking note is (None = session notes)
    period_label: str | None
    row_id: str | None
    phase: str | None
    kind: str                        # "period" | "pin"
    target: str                      # row or page id the link points at ("" = the period)
    snippet: str


class PeriodInfo(BaseModel):
    id: str
    position: int                    # 1-based position in serving order
    status: PeriodStatus
    reachable: bool
    label: str | None = None         # only for reachable periods


class PanelView(BaseModel):
    type: str
    state: dict[str, Any]
    settings: dict[str, Any]
    bound: dict[str, Any] = {}           # panel settings driven by strategy settings (effective values)
    bindings: dict[str, str] = {}        # panel setting -> "<section>/<key>" it's saved to (spec 60)
    locked: bool
    visible: bool                    # reveal panels are hidden during analysis
    carried: list[dict[str, Any]] = []   # read-only drawings from the analysis panel (reveal side)
    imported: list[dict[str, Any]] = []  # read-only drawings from earlier periods (chart; spec 11), with "src"
    imports: dict[str, Any] = {}         # {periods, override, row_default, sources: [{period, label}]}


class RowView(BaseModel):
    id: str
    title: str
    page: str                        # analysis page id, "summary", or "other"
    default_height: int
    analysis: PanelView | None       # None only for "other" rows (no longer in the strategy)
    reveal: PanelView | None
    analysis_prompt: str | None
    reveal_prompt: str | None
    analysis_notes: str
    reveal_notes: str
    analysis_edited_after_reveal: datetime | None = None
    layout: RowLayout
    orphan_has_state: bool = False   # "other" rows: saved drawings/view exist (kept, not shown)
    call: RowCall | None = None      # a per-period choice in the header (spec 21)


class PageInfo(BaseModel):
    id: str
    title: str
    kind: str                        # "analysis" | "other" | "summary" | "reveal"
    row_ids: list[str]
    visited: bool
    has_notes: bool


class GridCellView(BaseModel):
    row: str
    col_span: int
    row_span: int


class SummaryView(BaseModel):
    title: str
    columns: int
    min_cell_width: int
    cell_height: int
    cells: list[GridCellView]
    row_ids: list[str]               # summary-only rows below the grid
    show_row_notes: bool


class RevealSection(BaseModel):
    id: str                          # the analysis page id, or "summary" / "other"
    title: str
    row_ids: list[str]


class PeriodView(BaseModel):
    id: str
    label: str
    position: int
    total: int
    status: PeriodStatus
    phase: Phase
    is_current: bool
    cutoff: datetime
    analysis_start: datetime
    reveal_end: datetime
    rows: list[RowView]              # every row of every page (front ends pick by page)
    pages: list[PageInfo]            # sidebar order: analysis pages, other, summary, reveal
    current_page: str
    allow_early_reveal: bool
    summary: SummaryView
    reveal_sections: list[RevealSection]
    analysis_notes: str
    reveal_notes: str
    analysis_edited_after_reveal: datetime | None = None
    bookmarked: bool = False
    bookmark_label: str = ""
    backlink_count: int = 0          # notes linking here (spec 50)
    ui: dict[str, Any] = {}          # session-wide UI state (sidebar, collapsed reveal sections)
    inputs: dict[str, str] = {}      # this period's row calls (spec 21)

    def row(self, row_id: str) -> RowView:
        return next(r for r in self.rows if r.id == row_id)


class BarsPayload(BaseModel):
    bars: list[list[float]]          # [t (UTC seconds), o, h, l, c]
    limit: float                     # UTC seconds of the visibility limit
    future: list[float] = []         # expected bar times past the limit (calendar only, no prices)
    pip: float = 0.0001              # price change of one pip for the symbol
    interval: str = ""               # the interval showing (charts that switch timeframes, spec 21)
    lines: list[dict[str, Any]] = [] # several series: [{name, points: [[t, close], ...]}]
    anchor: float | None = None      # UTC seconds of the period's analysis start ("week" baseline)


class NavigationError(PermissionError):
    pass


# --------------------------------------------------------------------------- service

def params_hash(params: BaseModel) -> str:
    blob = json.dumps(params.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


VIEW_ONLY_STATE = {"import_periods", "interval", "viewports"}   # view choices a locked panel may still change


class JournalService:
    def __init__(self, source: BarSource | None = None, store: SessionStore | None = None,
                 user_settings: UserSettings | None = None, sources: SourceRegistry | None = None):
        # `sources`: the configured data source instances (spec 31). Without it, only "synthetic",
        # backed by `source` when given (tests, tools).
        self.sources = sources or SourceRegistry.single(source)
        self.pages_changed = False          # set by the last strategy-settings change (spec 21)
        self.store: SessionStore = store or MemoryStore()
        self.strategies = load_strategies()
        self.user_settings: UserSettings = user_settings or MemoryUserSettings()
        self.open: dict[str, SessionData] = {}

    # ----------------------------------------------------------- strategies & sessions

    def list_strategies(self) -> list[StrategyInfo]:
        out = []
        for cls in {id(c): c for c in self.strategies.values()}.values():     # aliases map to the same class
            out.append(StrategyInfo(
                id=cls.id, name=cls.name, description=cls.description, version=cls.version,
                params_schema=cls.Params.model_json_schema(),
                params_defaults=cls.Params().model_dump(mode="json"),
            ))
        return sorted(out, key=lambda s: s.name)

    def create_session(self, name: str, strategy_id: str, params: dict[str, Any],
                       order_mode: OrderMode = OrderMode.IN_ORDER, seed: int | None = None,
                       slug: str | None = None, source: str | None = None) -> SessionInfo:
        if slug:
            problem = self.slug_problem(slug)
            if problem:
                raise ValueError(problem)
        if strategy_id not in self.strategies:
            raise KeyError(f"unknown strategy '{strategy_id}'")
        snapshot = self.sources.snapshot(source or self.sources.default)      # raises ValueError
        strategy = self.strategies[strategy_id]()
        p = strategy.prepare_params(strategy.Params.model_validate(params))   # raises ValidationError
        periods = strategy.periods(p)
        ctx = PageContext(settings=self._settings_for(strategy, None))
        pages = {period.id: build_pages(strategy, p, period, ctx) for period in periods}
        issues = validate_session(periods, pages, order_mode)
        if issues:
            raise StrategyValidationError(issues)
        seed = seed if seed is not None else random.SystemRandom().randrange(1, 2**31)
        order = [period.id for period in periods]
        if order_mode is OrderMode.SHUFFLED:
            random.Random(seed).shuffle(order)
        data = SessionData(
            id=uuid.uuid4().hex, name=name.strip() or f"{strategy.name} · {strategy.summary(p)}",
            strategy=strategy, strategy_version=strategy.version, params=p, order_mode=order_mode, seed=seed,
            periods={period.id: period for period in periods}, order=order, pages=pages,
            status={pid: PeriodStatus.PENDING for pid in order}, opened_at=utcnow(),
            summary_text=strategy.summary(p),
            slug=slug or self.unique_slug(name.strip() or f"{strategy.name} {strategy.summary(p)}"),
            source=snapshot,
        )
        self.store.create(data)
        self.open[data.id] = data
        return self.session_info(data.id)

    def list_sessions(self) -> list[SessionSummary]:
        """All sessions in the store (open or not), most recently opened first."""
        items = self.store.summaries()
        for i, item in enumerate(items):         # open sessions: reflect in-memory progress
            if item.id in self.open:
                items[i] = summarize(self.open[item.id])
        return sorted(items, key=lambda x: (x.opened_at or x.created_at), reverse=True)

    def open_session(self, ref: str) -> SessionInfo:
        """Open by store reference (file path for SqliteStore, id for MemoryStore)."""
        for s in self.open.values():
            if ref in (s.id, str(s.path)):
                return self.session_info(s.id)
        data = self.store.load(ref, self.strategies)
        self.open[data.id] = data
        try:
            self._rebuild_pages(data)            # with the session's settings and period inputs (spec 21)
        except Exception:
            pass                                 # the store's plain build stays; validation already passed
        return self.session_info(data.id)

    def close_session(self, sid: str) -> None:
        s = self.open.pop(sid, None)
        if s:
            self.store.close(s)

    def rename_session(self, ref: str, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("name can't be empty")
        s, temp = self._by_ref(ref)
        if s.name != name:
            self._log(s, "name", "name", s.name, name)
        s.name = name
        self.store.set_name(s)
        if temp:
            self.store.close(s)

    # ----------------------------------------------------------- slugs (spec 07)

    def slug_problem(self, slug: str, ignore: str | None = None) -> str:
        """Why a slug can't be used ("" = it can). `ignore`: a session ref that may keep its own slug."""
        if not SLUG_PATTERN.match(slug):
            return "Use lowercase letters, digits and dashes (not at the start or end), at most 48"
        own = self._by_ref(ignore)[0].slug if ignore else None
        if slug != own and (self.store.slug_taken(slug) or any(x.slug == slug for x in self.open.values())):
            return f"There's already a session called '{slug}'"
        return ""

    def unique_slug(self, name: str) -> str:
        base = slugify(name)
        slug, n = base, 2
        while self.store.slug_taken(slug) or any(x.slug == slug for x in self.open.values()):
            suffix = f"-{n}"
            slug = base[:48 - len(suffix)].rstrip("-") + suffix
            n += 1
        return slug

    def set_slug(self, ref: str, slug: str) -> None:
        """Rename a session's address name (and file). Relative links and bookmarks are unaffected."""
        s, temp = self._by_ref(ref)
        try:
            if slug == s.slug:
                return
            problem = self.slug_problem(slug)
            if problem:
                raise ValueError(problem)
            old = s.slug
            self.store.set_slug(s, slug)
            self._log(s, "slug", "slug", old, slug)
        finally:
            if temp:
                self.store.close(s)

    def find_session(self, slug: str) -> str | None:
        """Store ref of the session with this slug, if any."""
        for x in self.open.values():
            if x.slug == slug:
                return str(x.path) if x.path else x.id
        for item in self.store.summaries():
            if item.slug == slug:
                return item.path or item.id
        return None

    # ----------------------------------------------------------- addresses (spec 07)

    def resolve_address(self, sid: str, text: str, context_period: str | None = None,
                        mode: str = "nav") -> ResolvedAddress:
        """Check an address (or a legacy link) against the session.

        mode "nav": the address bar and bookmarks (current or completed periods).
        mode "link": a link in a note (the target must be analyzed or complete, or the note's own period).
        Raises AddressError / NavigationError with a readable message.
        """
        s = self._session(sid)
        a = parse_any(text.strip(), context_period)
        if a.session and a.session != s.slug:
            ref = self.find_session(a.session)
            if ref is None:
                raise AddressError(f"There's no session called '{a.session}'")
            return ResolvedAddress(session=a.session, open_session=ref, absolute=a.format())
        period = a.period or self._current(s) or (s.order[-1] if s.order else None)
        if period is None or period not in s.periods:
            raise AddressError(f"This session has no period '{a.period}'")
        if mode == "link":
            if not self._linkable(s, period, context_period or ""):
                raise NavigationError("This period hasn't been analyzed yet")
        self._require_reachable(s, period)
        revealed = s.status[period] is not PeriodStatus.PENDING
        pages = s.pages[period]
        page_ids = set(pages.page_ids()) | ({OTHER} if self._orphans(s, period) else set())
        rows = {r.id: r for r in s.rows_of(period)}
        page = a.page
        warnings: list[str] = []
        if page == REVEAL and not revealed:
            raise NavigationError("This period hasn't been revealed yet")
        if page and page != REVEAL and page not in page_ids:
            raise AddressError(f"This period has no page '{page}'")
        hls: list[Highlight] = []
        for h in a.highlights:
            if h.row not in rows:
                if not page and h.row in page_ids | ({REVEAL} if revealed else set()) and not (h.marker or h.x):
                    page = h.row                     # a legacy `period:<id>#<page>` link
                    continue
                warnings.append(f"No row '{h.row}' in this period")
                continue
            if h.side == "reveal" and not revealed:
                raise NavigationError("This period hasn't been revealed yet")
            if h.marker and not self._has_marker(s, period, h.row, h.side, h.marker):
                warnings.append(f"No marker '{h.marker}' on '{h.row}'")
                h = Highlight(row=h.row, side=h.side)
            hls.append(h)
        if not page and hls:
            first = hls[0]
            page = REVEAL if revealed else pages.page_of(first.row) or SUMMARY
        out = Address(session=s.slug, period=period, page=page, highlights=tuple(hls))
        return ResolvedAddress(
            session=s.slug, period_id=period, page=page,
            highlights=[{**h.as_dict(), "raw": h.format()} for h in hls],
            absolute=out.format(), relative=out.relative_form(), warnings=warnings)

    def address_completions(self, sid: str, text: str, limit: int = 12) -> list[dict[str, str]]:
        """Suggestions while typing in the address bar: periods, then pages, rows and markers.

        Accepts a partial address (`fxt://slug/2024-W0`, `.../2024-W07/su`, `...?hl=panel/da`) or
        plain words matched against period labels and ids ("jan 8"). Only reachable periods.
        """
        s = self._session(sid)
        base = f"fxt://{s.slug}/"
        raw = text.strip()
        reachable = [pid for pid in s.order
                     if s.status[pid] is PeriodStatus.COMPLETE or pid == self._current(s)]
        out: list[dict[str, str]] = []

        def add(address: str, title: str, detail: str = "") -> None:
            if len(out) < limit:
                out.append({"address": address, "title": title, "detail": detail})

        if raw.startswith("fxt:"):
            rest = raw[6:] if raw.startswith("fxt://") else raw[4:].lstrip("/")
            if raw.startswith("fxt://"):
                slug, _, rest = rest.partition("/")
                if slug != s.slug:
                    return out
            path, has_q, query = rest.partition("?")
            parts = path.split("/")
            if not has_q and len(parts) <= 1:                       # typing the period
                q = parts[0].lower()
                for pid in reversed(reachable):
                    if q in pid.lower():
                        add(base + pid, s.periods[pid].label, pid)
                return out
            pid = parts[0]
            if pid not in reachable:
                return out
            label = s.periods[pid].label
            pages = s.pages[pid]
            revealed = s.status[pid] is not PeriodStatus.PENDING
            page_list = [(p.id, p.title) for p in pages.analysis] + [(SUMMARY, pages.summary.title)]
            if revealed:
                page_list.append((REVEAL, "Reveal"))
            if not has_q:                                            # typing the page
                q = parts[1].lower() if len(parts) > 1 else ""
                for pg, title in page_list:
                    if pg.startswith(q):
                        add(f"{base}{pid}/{pg}", f"{label} · {title}", pg)
                return out
            prefix = raw[:raw.rfind("hl=") + 3] if "hl=" in query else raw + ("&" if query else "") + "hl="
            current = query[query.rfind("hl=") + 3:] if "hl=" in query else ""
            q = current.lower().removeprefix("panel/")
            for row in s.rows_of(pid):
                if row.id.startswith(q.split("/")[0]) and "/" not in q:
                    add(prefix + f"panel/{row.id}", f"{row.title}", "highlight the panel")
                for side in ("analysis", "reveal"):
                    for d in (s.panel_state.get((pid, row.id, side)) or {}).get("drawings", []):
                        name = d.get("name")
                        if name and f"{row.id}/{name}".startswith(q):
                            add(prefix + f"panel/{row.id}/{name}", f"{row.title} · {name}", "marker")
            return out
        words = [w for w in raw.lower().split() if w]
        for pid in reversed(reachable):
            hay = f"{s.periods[pid].label} {pid}".lower()
            if all(w in hay for w in words):
                add(base + pid, s.periods[pid].label, pid)
        return out

    def _has_marker(self, s: SessionData, period_id: str, row_id: str, side: str | None, name: str) -> bool:
        sides = [side] if side else ["analysis", "reveal"]
        for sd in sides:
            for d in (s.panel_state.get((period_id, row_id, sd)) or {}).get("drawings", []):
                if d.get("name") == name:
                    return True
        return False

    def duplicate_session(self, ref: str) -> SessionSummary:
        """Same strategy, params and settings; fresh progress and notes. Not opened."""
        s, temp = self._by_ref(ref)
        try:
            src = s.source["slug"] if self.sources.instance(s.source["slug"]) else None
            info = self.create_session(f"{s.name} (copy)", s.strategy.id, s.params.model_dump(mode="json"),
                                       s.order_mode, s.seed, source=src)
        finally:
            if temp:
                self.store.close(s)
        copy = self.open.pop(info.id)
        for section, values in s.settings.items():          # session-scope settings come along
            copy.settings[section] = dict(values)
            self.store.put_settings(copy, section)
        self.store.close(copy)
        return summarize(copy)

    def delete_session(self, ref: str) -> None:
        for sid, s in list(self.open.items()):
            if ref in (s.id, str(s.path)):
                self.close_session(sid)
        self.store.delete(ref)

    def _by_ref(self, ref: str) -> tuple[SessionData, bool]:
        for s in self.open.values():
            if ref in (s.id, str(s.path)):
                return s, False
        return self.store.load(ref, self.strategies), True

    def session_info(self, sid: str) -> SessionInfo:
        s = self._session(sid)
        return SessionInfo(
            id=s.id, name=s.name, strategy_id=s.strategy.id, strategy_name=s.strategy.name,
            summary=s.strategy.summary(s.params), order_mode=s.order_mode, seed=s.seed,
            total=len(s.order),
            completed=sum(1 for v in s.status.values() if v is PeriodStatus.COMPLETE),
            bookmarks=len(s.bookmarks), current_period_id=self._current(s),
            path=str(s.path) if s.path else None, slug=s.slug,
            strategy_changed=s.strategy_version != s.strategy.version,
            source_slug=s.source["slug"], source_name=self._source_name(s), source_problem=self.source_problem(s),
        )

    # ----------------------------------------------------------- navigation

    def periods(self, sid: str) -> list[PeriodInfo]:
        s = self._session(sid)
        current = self._current(s)
        out = []
        for i, pid in enumerate(s.order, start=1):
            reachable = s.status[pid] is PeriodStatus.COMPLETE or pid == current
            out.append(PeriodInfo(id=pid, position=i, status=s.status[pid], reachable=reachable,
                                  label=s.periods[pid].label if reachable else None))
        return out

    def load_period(self, sid: str, period_id: str) -> PeriodView:
        s = self._session(sid)
        self._require_reachable(s, period_id)
        return self._period_view(s, period_id)

    def row_view(self, sid: str, period_id: str, row_id: str) -> RowView:
        """One row of a period as stored now (front ends re-read it when a row is rebuilt)."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        for row in self._period_view(s, period_id).rows:
            if row.id == row_id:
                return row
        raise KeyError(f"period '{period_id}' has no row '{row_id}'")

    def reveal(self, sid: str, period_id: str) -> PeriodView:
        s = self._session(sid)
        if period_id != self._current(s) or s.status[period_id] is not PeriodStatus.PENDING:
            raise NavigationError("only the current period's analysis can be revealed")
        s.status[period_id] = PeriodStatus.ANALYZED
        self.store.set_status(s, period_id)
        self._set_page(s, period_id, REVEAL)
        return self._period_view(s, period_id)

    def set_page(self, sid: str, period_id: str, page_id: str) -> None:
        """Remember the open page of a period (and that it was visited)."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        allowed = set(s.pages[period_id].page_ids())
        if self._orphans(s, period_id):
            allowed.add(OTHER)
        if s.status[period_id] is not PeriodStatus.PENDING:
            allowed.add(REVEAL)
        if page_id not in allowed:
            raise KeyError(f"period '{period_id}' has no page '{page_id}'")
        self._set_page(s, period_id, page_id)

    def _set_page(self, s: SessionData, period_id: str, page_id: str) -> None:
        pp = s.page_progress.get(period_id) or PageProgress()
        visited = pp.visited if page_id in pp.visited else [*pp.visited, page_id]
        if pp.current == page_id and visited is pp.visited:
            return
        s.page_progress[period_id] = PageProgress(current=page_id, visited=visited)
        self.store.put_page_progress(s, period_id)

    UI_KEYS = {"sidebar_collapsed": bool, "reveal_sections_collapsed": list,
               "panel_dialog_split": float,   # share of the panel dialog's height given to the panel
               "summary_layout": dict}        # summary grid sizes: {columns, col_weights, row_heights}

    def set_ui(self, sid: str, key: str, value: Any) -> None:
        """Session-wide UI state (spec 06): sidebar collapsed, collapsed reveal sections."""
        s = self._session(sid)
        kind = self.UI_KEYS.get(key)
        if kind is float and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        if kind is None or not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
            raise ValueError(f"unknown UI setting '{key}' or wrong type")
        if kind is list:
            value = [str(v) for v in value][:200]
        if kind is float:
            value = min(0.9, max(0.2, float(value)))
        if key == "summary_layout":
            value = self._summary_layout(value)
        s.ui[key] = value
        self.store.put_ui(s, key)

    @staticmethod
    def _summary_layout(value: dict[str, Any]) -> dict[str, Any]:
        """Custom summary grid sizes (spec 06); {} = even. Column weights apply to one column count."""
        out: dict[str, Any] = {}
        cols = value.get("col_weights")
        if isinstance(cols, list) and cols and isinstance(value.get("columns"), int):
            out["columns"] = max(1, min(12, value["columns"]))
            out["col_weights"] = [min(20.0, max(0.05, float(w))) for w in cols[:12]]
        rows = value.get("row_heights")
        if isinstance(rows, list) and rows:
            out["row_heights"] = [int(min(2000, max(120, float(h)))) for h in rows[:50]]
        return out

    def next_period(self, sid: str) -> str | None:
        """Finish the current period's reveal; returns the new current period id (None = done)."""
        s = self._session(sid)
        current = self._current(s)
        if current is None or s.status[current] is not PeriodStatus.ANALYZED:
            raise NavigationError("reveal the current period before moving on")
        s.status[current] = PeriodStatus.COMPLETE
        self.store.set_status(s, current)
        return self._current(s)

    # ----------------------------------------------------------- data sources (spec 31)

    def source_list(self) -> list[SourceView]:
        out = []
        reg = self.sources
        for inst in reg.instances():
            t = reg.type_of(inst)
            secret = t.secret_fields() if t else []
            out.append(SourceView(
                slug=inst.slug, name=inst.name, type=inst.type, type_name=t.name if t else inst.type,
                origin=inst.origin, summary=reg.summary(inst), params=dict(inst.params), secret_fields=secret,
                secrets_set=[k for k in secret if reg.secrets.get(inst.slug, k)],
                is_default=inst.slug == reg.default, available=t is not None))
        return out

    def source_types(self) -> list[dict[str, Any]]:
        """Types a user may add, with their generated form fields."""
        out = []
        for tid, t in sorted(self.sources.types.items(), key=lambda kv: kv[1].name.lower()):
            if tid == "synthetic":
                continue
            fields = [f.model_dump(mode="json") for f in describe(t.Params)]
            secret = set(t.secret_fields())
            for f in fields:
                extra = t.Params.model_fields[f["key"]].json_schema_extra
                extra = extra if isinstance(extra, dict) else {}
                f["secret"] = f["key"] in secret
                f["browse"] = extra.get("browse", "")
            out.append({"id": tid, "name": t.name, "description": t.description, "fields": fields})
        return out

    def _source_name(self, s: SessionData) -> str:
        inst = self.sources.instance(s.source["slug"])
        return inst.name if inst else s.source.get("name") or s.source["slug"]

    def source_problem(self, s: SessionData) -> SourceProblem | None:
        snap = s.source
        inst = self.sources.instance(snap["slug"])
        if inst is None:
            return SourceProblem(level="error", message=f"This session's data source '{snap.get('name') or snap['slug']}' "
                                 "no longer exists. Choose another to see its charts.")
        if self.sources.type_of(inst) is None:
            return SourceProblem(level="error", message=f"The data source '{inst.name}' needs the '{inst.type}' type, "
                                 "whose plugin isn't loaded.")
        try:
            self.sources.source(inst.slug)
        except SourceError as exc:
            return SourceProblem(level="error", message=f"The data source '{inst.name}' can't be opened: {exc}")
        if inst.type != snap["type"]:
            return SourceProblem(level="warning", message=f"The data source '{inst.name}' is now a different kind of "
                                 "source than when this session was made.", changes=[f"type: {snap['type']} → {inst.type}"])
        old, new = snap.get("params", {}), inst.params
        changes = [f"{k}: {old.get(k, '—')} → {new.get(k, '—')}" for k in sorted(set(old) | set(new))
                   if old.get(k) != new.get(k)]
        if changes:
            return SourceProblem(level="warning", message=f"The data source '{inst.name}' changed since this session "
                                 "was made, so its charts may differ from what you saw.", changes=changes)
        return None

    def _bar_source(self, s: SessionData) -> BarSource:
        try:
            return self.sources.source(s.source["slug"])
        except SourceError as exc:
            raise SourceError(f"No data: {exc}") from None

    def set_session_source(self, sid: str, slug: str) -> SessionInfo:
        """Point a session at a data source instance (also: accept a changed one)."""
        s = self._session(sid)
        old = s.source
        s.source = self.sources.snapshot(slug)
        if (old.get("slug"), old.get("params")) != (s.source["slug"], s.source["params"]):
            self._log(s, "source", "source", f"{old.get('name') or old.get('slug')} {old.get('params') or ''}".strip(),
                      f"{s.source['name']} {s.source['params'] or ''}".strip())
        s.table_cache.clear()
        self.store.set_source(s)
        return self.session_info(sid)

    def set_default_source(self, slug: str) -> None:
        self.sources.set_default(slug)

    @staticmethod
    def _chart_needs(pages_by_period: dict[str, PeriodPages]) -> dict[tuple[str, Interval], tuple[datetime, datetime]]:
        """(symbol, interval) -> overall time range of every chart in the session (both sides)."""
        needs: dict[tuple[str, Interval], tuple[datetime, datetime]] = {}
        for pages in pages_by_period.values():
            for row in pages.all_rows():
                for side in (Side.ANALYSIS, Side.REVEAL):
                    spec = row.spec(side)
                    if spec is None or spec.type != "chart":
                        continue
                    st = ChartState.model_validate(spec.state)
                    ranges = dict(st.choices) or {st.interval: st.range}
                    for sym in (st.series or [st.symbol]):
                        for iv, rng in ranges.items():
                            key = (sym, iv)
                            a, b = needs.get(key, (rng.start, rng.end))
                            needs[key] = (min(a, rng.start), max(b, rng.end))
        return needs

    def coverage(self, slug: str, strategy_id: str, params: dict[str, Any]) -> list[str]:
        """What a new session of this strategy would miss in the source (warnings; [] = all there)."""
        if strategy_id not in self.strategies:
            raise KeyError(f"unknown strategy '{strategy_id}'")
        strategy = self.strategies[strategy_id]()
        p = strategy.prepare_params(strategy.Params.model_validate(params))
        ctx = PageContext(settings=self._settings_for(strategy, None))
        pages = {period.id: build_pages(strategy, p, period, ctx) for period in strategy.periods(p)}
        return self._coverage(slug, self._chart_needs(pages))

    def session_coverage(self, sid: str, slug: str) -> list[str]:
        s = self._session(sid)
        return self._coverage(slug, self._chart_needs(s.pages))

    def _coverage(self, slug: str, needs) -> list[str]:
        from ..sources.adapter import base_interval
        try:
            src = self.sources.source(slug)
        except SourceError as exc:
            return [str(exc)]
        native = getattr(src, "native_source", None)
        inv = native.inventory() if native is not None and hasattr(native, "inventory") else None
        have = frozenset(getattr(native, "native", ())) if native is not None else frozenset()
        out: list[str] = []
        seen: set[tuple[str, Interval]] = set()
        for (symbol, interval), (a, b) in sorted(needs.items(), key=lambda kv: (kv[0][0], kv[0][1].nominal)):
            base = base_interval(interval, have) if have else interval
            if base is None:
                out.append(f"{symbol} {interval.value}: this source can't provide {interval.value} bars")
                continue
            if inv is None or (symbol, base) in seen:
                continue
            seen.add((symbol, base))
            if symbol not in inv:
                out.append(f"{symbol}: not in this source")
                continue
            years = set(inv[symbol].get(base, []))
            want = set(range(a.year, b.year + 1))
            missing = sorted(want - years)
            if missing:
                out.append(f"{symbol} {base.value}: no data for {_years_text(missing)}")
        # one line per symbol is enough when the whole symbol is missing
        return list(dict.fromkeys(out))

    # ----------------------------------------------------------- data

    def bars(self, sid: str, period_id: str, side: Side, row_id: str) -> BarsPayload:
        s = self._session(sid)
        self._require_reachable(s, period_id)
        period = s.periods[period_id]
        if side is Side.REVEAL and s.status[period_id] is PeriodStatus.PENDING:
            raise VisibilityViolation("reveal data is not available before Reveal is pressed")
        row = self._row(s, period_id, row_id)
        spec = row.spec(side)
        if spec is None or spec.type != "chart":
            raise KeyError(f"row '{row_id}' has no chart on the {side.value} side")
        state = ChartState.model_validate(self._chart_state(s, period_id, row_id, side, spec))
        limit = period.cutoff if side is Side.ANALYSIS else period.reveal.end
        view = DataView(self._bar_source(s), limit)
        rng = state.effective_range()
        lines: list[dict[str, Any]] = []
        if state.series:
            # several series (spec 21): one line each; `bars` is the first, for the time axis and drawings
            frames = []
            for sym in state.series:
                df = view.bars(sym, state.interval, rng.start, min(rng.end, limit), seed=state.data_seed)
                frames.append(df)
                lines.append({"name": sym.split(":")[-1],
                              "points": df.select(pl.col("time").dt.epoch("s").cast(pl.Float64), "close").rows()})
            df = frames[0]
        else:
            df = view.bars(state.symbol, state.interval, rng.start, min(rng.end, limit), seed=state.data_seed)
        bars = (
            df.select(pl.col("time").dt.epoch("s").cast(pl.Float64), "open", "high", "low", "close")
            .rows()
        )
        future: list[float] = []
        if side is Side.ANALYSIS:
            # A time axis past the cutoff, so drawings can extend into the coming week and land
            # on the same times the reveal chart uses. Calendar only: says nothing about prices.
            future = [t.timestamp() for t in fx_bar_times(
                state.interval.nominal, state.interval is Interval.D1, limit, period.reveal.end)]
        return BarsPayload(bars=[list(b) for b in bars], limit=limit.timestamp(), future=future,
                           pip=pip_size(state.symbol), interval=state.interval.value,
                           lines=[{"name": ln["name"], "points": [list(x) for x in ln["points"]]} for ln in lines],
                           anchor=period.analysis.start.timestamp())

    def table(self, sid: str, period_id: str, side: Side, row_id: str) -> TableData:
        """Compute a `table` panel (spec 10) with data limited to the panel's side."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        period = s.periods[period_id]
        if side is Side.REVEAL and s.status[period_id] is PeriodStatus.PENDING:
            raise VisibilityViolation("reveal data is not available before Reveal is pressed")
        spec = self._row(s, period_id, row_id).spec(side)
        if spec is None or spec.type != "table":
            raise KeyError(f"row '{row_id}' has no table on the {side.value} side")
        key = (period_id, row_id, side.value)
        cached = s.table_cache.get(key)
        if cached is not None:
            return cached
        state = TableState.model_validate(spec.state)
        limit = period.cutoff if side is Side.ANALYSIS else period.reveal.end
        try:
            data = run_compute(s.strategy, state.source, s.params, period, DataView(self._bar_source(s), limit),
                               state.args, self._ctx(s, period_id))
            data = TableData.model_validate(data)
        except (VisibilityViolation, KeyError, SourceError):
            raise
        except Exception as exc:            # a strategy bug must not take the app down
            raise ValueError(f"computing '{state.source}' failed: {exc}") from exc
        s.table_cache[key] = data
        return data

    # ----------------------------------------------------------- saving

    def save_panel_state(self, sid: str, period_id: str, row_id: str, side: Side,
                         state: dict[str, Any]) -> None:
        s = self._session(sid)
        self._require_reachable(s, period_id)
        # a locked panel's content is final, but how many earlier periods it shows is a view choice
        if self._locked(s, period_id, side) and set(state) - VIEW_ONLY_STATE:
            raise NavigationError("this panel is locked")
        row = self._row(s, period_id, row_id)
        spec = row.spec(side)
        if spec is None:
            raise KeyError(f"row '{row_id}' has no {side.value} panel")
        key = (period_id, row_id, side.value)
        # merge over what was saved before (viewport and drawings are saved separately)
        merged = {**s.panel_state.get(key, spec.state), **state}
        if spec.type == "chart":
            # the strategy decides symbols and data ranges; a front end only picks among its choices
            merged.update({k: spec.state[k] for k in STRATEGY_OWNED_CHART_KEYS if k in spec.state})
        # reject malformed state; store the normalised form (e.g. drawing times as ISO strings)
        merged = PANEL_TYPES[spec.type].State.model_validate(merged).model_dump(mode="json")
        # never let a front end widen the data range past what the strategy defined
        merged["range"] = spec.state["range"]
        s.panel_state[key] = merged
        self.store.put_panel_state(s, key)

    def save_panel_settings(self, sid: str, row_id: str, side: Side, settings: dict[str, Any]) -> None:
        s = self._session(sid)
        key = (row_id, side.value)
        merged = {**s.panel_settings.get(key, {}), **settings}     # front ends send only what changed
        s.panel_settings[key] = PANEL_TYPES[self._panel_type(s, row_id, side)].Settings.model_validate(
            merged).model_dump(mode="json")
        self.store.put_panel_settings(s, (row_id, side.value))

    def save_row_layout(self, sid: str, row_id: str, layout: dict[str, Any]) -> None:
        s = self._session(sid)
        merged = {**s.layout.get(row_id, RowLayout()).model_dump(), **layout}
        if merged.get("height") is not None:                   # None = back to the default height
            merged["height"] = max(MIN_ROW_HEIGHT, min(MAX_ROW_HEIGHT, int(merged["height"])))
        s.layout[row_id] = RowLayout.model_validate(merged)
        self.store.put_layout(s, row_id)

    def save_note(self, sid: str, period_id: str | None, row_id: str | None, phase: Phase | None,
                  text: str) -> None:
        """Save a note. All notes stay editable; analysis notes edited after Reveal get a marker."""
        s = self._session(sid)
        if period_id:
            self._require_reachable(s, period_id)
            if phase is None:
                raise ValueError("period and panel notes need a phase")
        key: NoteKey = (period_id or "", row_id or "", phase.value if (period_id and phase) else "")
        note = s.notes.get(key) or NoteRecord()
        if note.text == text and note.created_at is not None:
            return
        now = utcnow()
        note.text = text
        note.created_at = note.created_at or now
        note.updated_at = now
        if period_id and phase is Phase.ANALYSIS and s.status[period_id] is not PeriodStatus.PENDING:
            note.edited_after_reveal_at = now
        s.notes[key] = note
        self.store.put_note(s, key)

    def session_notes(self, sid: str) -> str:
        return self._note(self._session(sid), ("", "", "")).text

    def link_index(self, sid: str) -> dict[str, dict[str, Any]]:
        """What note rendering needs to style period links and pins: status and row ids per period.

        Labels are only given for reachable periods (nothing about periods ahead is revealed).
        """
        s = self._session(sid)
        current = self._current(s)
        out: dict[str, dict[str, Any]] = {}
        for pid in s.order:
            reachable = s.status[pid] is PeriodStatus.COMPLETE or pid == current
            out[pid] = {"status": s.status[pid].value, "rows": [r.id for r in s.rows_of(pid)],
                        "pages": s.pages[pid].page_ids(),
                        "label": s.periods[pid].label if reachable else None}
        return out

    # ----------------------------------------------------------- period links (spec 50)

    @staticmethod
    def _linkable(s: SessionData, period_id: str, context_period: str) -> bool:
        """Eligibility rule: analysis complete (analyzed/complete), or the note's own period."""
        return period_id == context_period or s.status.get(period_id) in (PeriodStatus.ANALYZED,
                                                                          PeriodStatus.COMPLETE)

    def link_targets(self, sid: str, query: str = "", context_period: str = "",
                     limit: int = 30) -> list[LinkTarget]:
        """Periods the `[[` picker offers: eligible only; bookmarked first, then most recent first."""
        s = self._session(sid)
        words = [w for w in query.lower().split() if w]
        out: list[LinkTarget] = []
        for i, pid in enumerate(s.order):
            if not self._linkable(s, pid, context_period):
                continue
            label = s.periods[pid].label
            bm = self._period_bookmark(s, pid)
            hay = f"{label} {pid} {bm.label if bm else ''}".lower()
            if any(w not in hay for w in words):
                continue
            out.append(LinkTarget(period_id=pid, label=label, status=s.status[pid], position=i + 1,
                                  bookmarked=bm is not None, bookmark_label=bm.label if bm else "",
                                  markdown=period_link(pid, label)))
        out.sort(key=lambda t: (not t.bookmarked, -t.position))
        return out[:limit]

    def link_target_parts(self, sid: str, period_id: str, context_period: str = "") -> list[LinkTargetPart]:
        """Pages and rows of an eligible period, for linking to part of it."""
        s = self._session(sid)
        if period_id not in s.periods or not self._linkable(s, period_id, context_period):
            raise NavigationError("This period hasn't been analyzed yet")
        label = s.periods[period_id].label
        pages = s.pages[period_id]
        out: list[LinkTargetPart] = []
        for page in pages.analysis:
            out.append(LinkTargetPart(id=page.id, title=page.title, kind="page", page_title=page.title,
                                      markdown=period_link(period_id, f"{label} · {page.title}", page=page.id)))
            for row in page.rows:
                out.append(LinkTargetPart(id=row.id, title=row.title, kind="row", page_title=page.title,
                                          markdown=period_link(period_id, f"{label} · {row.title}", row=row.id)))
        out.append(LinkTargetPart(id=SUMMARY, title=pages.summary.title, kind="page", page_title=pages.summary.title,
                                  markdown=period_link(period_id, f"{label} · {pages.summary.title}", page=SUMMARY)))
        for row in pages.summary.rows:
            out.append(LinkTargetPart(id=row.id, title=row.title, kind="row", page_title=pages.summary.title,
                                      markdown=period_link(period_id, f"{label} · {row.title}", row=row.id)))
        if s.status[period_id] is not PeriodStatus.PENDING:
            out.append(LinkTargetPart(id=REVEAL, title="Reveal", kind="page", page_title="Reveal",
                                      markdown=period_link(period_id, f"{label} · Reveal", page=REVEAL)))
        return out

    def copy_link(self, sid: str, period_id: str, target: str = "") -> str:
        """Markdown for "Copy link" (period, page or row). Any reachable period may be copied;
        the link renders locked where it isn't eligible yet."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        label = s.periods[period_id].label
        page = row = ""
        if target:
            title = next((p.title for p in s.pages[period_id].analysis if p.id == target), None)
            if title is None:
                title = {SUMMARY: s.pages[period_id].summary.title, REVEAL: "Reveal", OTHER: "Other"}.get(target)
            if title is None:
                title, row = self._row(s, period_id, target).title, target
            else:
                page = target
            label = f"{label} · {title}"
        return period_link(period_id, label, page=page, row=row)

    def pin_link(self, sid: str, period_id: str, row_id: str, side: Side, x: float, x2: float | None = None,
                 y: str | None = None, note_period: str = "", label: str = "") -> PinLink:
        """Markdown for a pin on a panel (spec 50). `x`/`x2` are UTC seconds (chart panels),
        `y` the price as the panel formats it. `&period=` is added when the note isn't in that period."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        row = self._row(s, period_id, row_id)
        if row.spec(side) is None:
            raise KeyError(f"row '{row_id}' has no {side.value} panel")
        if x2 is not None and x2 < x:
            x, x2 = x2, x
        t1 = datetime.fromtimestamp(x, timezone.utc)
        t2 = datetime.fromtimestamp(x2, timezone.utc) if x2 is not None and x2 != x else None
        if not label:                            # no %-d: it isn't portable to Windows
            short = lambda t: f"{t.day} {t:%b %H:%M}"
            label = (f"{t1:%a} {short(t1)}" if t2 is None else f"{short(t1)} – {short(t2)}") + (f" @ {y}" if y else "")
        iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
        md = pin_link(label, row_id, side.value, iso(t1), iso(t2) if t2 else None, y, period_id)
        return PinLink(markdown=md, label=label)

    def marker_link(self, sid: str, period_id: str, row_id: str, side: Side, name: str) -> str:
        """Markdown for a named marker (spec 07): `[name · row · period](fxt:/<period>?hl=panel/<row>/<name>)`."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        row = self._row(s, period_id, row_id)
        h = Highlight(row=row_id, side="reveal" if side is Side.REVEAL else None, marker=name)
        label = f"{name} · {row.title} · {s.periods[period_id].label}"
        return period_link_for(label, Address(period=period_id, highlights=(h,)))

    def backlinks(self, sid: str, period_id: str) -> list[BacklinkHit]:
        """Notes (anywhere in the session) that link to this period, by period link or pin."""
        s = self._session(sid)
        position = {pid: i for i, pid in enumerate(s.order)}
        hits: list[BacklinkHit] = []
        for (pid, rid, phase), note in s.notes.items():
            if not note.text or not any(k in note.text for k in ("period:", "pin:", "fxt:")):
                continue
            for link in extract_links(note.text):
                if link.session and link.session != s.slug:
                    continue
                target_period = link.period_id or (pid or None)
                if target_period != period_id:
                    continue
                hits.append(BacklinkHit(
                    period_id=pid or None, period_label=s.periods[pid].label if pid in s.periods else None,
                    row_id=rid or None, phase=phase or None, kind=link.kind, target=link.target,
                    snippet=link.line if len(link.line) <= 140 else link.line[:139] + "…"))
        hits.sort(key=lambda h: (h.period_id is not None, position.get(h.period_id or "", -1),
                                 h.row_id or "", h.phase or ""))
        return hits

    def notes_with_tag(self, sid: str, tag: str) -> list[TagHit]:
        """Notes containing `tag` (case-insensitive), in serving order; session notes first."""
        s = self._session(sid)
        tag = tag.lower().lstrip("#")
        position = {pid: i for i, pid in enumerate(s.order)}
        hits: list[TagHit] = []
        for (period_id, row_id, phase), note in s.notes.items():
            if not note.text or tag not in {t for t, _ in extract_tags(note.text)}:
                continue
            if period_id and period_id not in s.periods:
                continue
            hits.append(TagHit(
                period_id=period_id or None, period_label=s.periods[period_id].label if period_id else None,
                row_id=row_id or None, phase=phase or None, snippet=_snippet(note.text, tag)))
        hits.sort(key=lambda h: (h.period_id is not None, position.get(h.period_id or "", -1),
                                 h.row_id or "", h.phase or ""))
        return hits

    def tags(self, sid: str) -> list[TagInfo]:
        counts = self._session(sid).tag_counts()
        return sorted((TagInfo(tag=k, display=d, count=n) for k, (d, n) in counts.items()),
                      key=lambda t: (-t.count, t.tag))

    # ----------------------------------------------------------- bookmarks

    def add_bookmark(self, sid: str, address: str, label: str = "") -> BookmarkInfo:
        """Bookmark an address (spec 07). Stored relative; an identical address is updated instead."""
        s = self._session(sid)
        r = self.resolve_address(sid, address)
        if r.open_session:
            raise AddressError("Bookmarks are per session: open that session to bookmark it")
        rel = r.relative
        existing = next((b for b in s.bookmarks.values() if b.address == rel), None)
        bid = existing.id if existing else max(s.bookmarks, default=0) + 1
        s.bookmarks[bid] = Bookmark(id=bid, address=rel, period_id=r.period_id or "", label=label.strip(),
                                    created_at=existing.created_at if existing else utcnow())
        self.store.put_bookmark(s, bid)
        return self._bookmark_info(s, s.bookmarks[bid])

    def update_bookmark(self, sid: str, bookmark_id: int, label: str) -> None:
        s = self._session(sid)
        b = s.bookmarks[bookmark_id]
        s.bookmarks[bookmark_id] = b.model_copy(update={"label": label.strip()})
        self.store.put_bookmark(s, bookmark_id)

    def delete_bookmark(self, sid: str, bookmark_id: int) -> None:
        s = self._session(sid)
        if s.bookmarks.pop(bookmark_id, None) is not None:
            self.store.delete_bookmark(s, bookmark_id)

    def set_bookmark(self, sid: str, period_id: str, on: bool, label: str = "") -> None:
        """Bookmark a whole period (`fxt:/<period>`), or remove every bookmark into it."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        if on:
            self.add_bookmark(sid, f"fxt:/{period_id}", label)
        else:
            for b in [b for b in s.bookmarks.values() if b.period_id == period_id]:
                self.delete_bookmark(sid, b.id)

    def bookmarks(self, sid: str) -> list[BookmarkInfo]:
        s = self._session(sid)
        out = [self._bookmark_info(s, b) for b in s.bookmarks.values() if b.period_id in s.periods]
        return sorted(out, key=lambda b: (b.position, b.id))

    def _bookmark_info(self, s: SessionData, b: Bookmark) -> BookmarkInfo:
        try:
            absolute = parse_address(b.address).format(s.slug)
        except AddressError:
            absolute = b.address
        return BookmarkInfo(id=b.id, address=b.address, absolute=absolute, period_id=b.period_id, label=b.label,
                            period_label=s.periods[b.period_id].label, position=s.order.index(b.period_id) + 1,
                            status=s.status[b.period_id])

    @staticmethod
    def _period_bookmark(s: SessionData, period_id: str) -> Bookmark | None:
        """The first bookmark into a period (for "bookmarked" flags and picker ranking)."""
        return next((b for b in s.bookmarks.values() if b.period_id == period_id), None)

    # ----------------------------------------------------------- settings (spec 60)

    def settings_sections(self, sid: str | None = None) -> list[SettingsSectionView]:
        """Plugin and strategy sections with their values; session values only with a session open."""
        s = self.open.get(sid) if sid else None
        out = []
        for section_id, (info, model) in collect_sections(self.strategies).items():
            out.append(section_view(info, model, self.user_settings.get(section_id),
                                    self._session_layer(s, section_id)))
        return out

    def set_setting(self, section: str, key: str, value: Any, scope: Scope,
                    sid: str | None = None) -> SettingsSectionView:
        info, model = self._section(section)
        s = self._scope_session(section, scope, sid)
        if scope == "user":
            layer = self.user_settings.get(section)
            layer[key] = validate_value(model, key, value)
            self.user_settings.put(section, layer)
        else:
            assert s is not None
            base = self.user_settings.get(section)
            layer = dict(s.settings.get(section, {}))
            old = layer.get(key)
            layer[key] = validate_value(model, key, value, base)
            s.settings[section] = layer
            self.store.put_settings(s, section)
            if old != layer[key]:
                self._log(s, "setting", f"{section}/{key}", old, layer[key])
        self._settings_changed(section)
        return section_view(info, model, self.user_settings.get(section), self._session_layer(
            s or (self.open.get(sid) if sid else None), section))

    def reset_setting(self, section: str, key: str, scope: Scope, sid: str | None = None) -> SettingsSectionView:
        """Remove a value from one scope (user: back to the default; session: back to the user value)."""
        info, model = self._section(section)
        s = self._scope_session(section, scope, sid)
        if scope == "user":
            layer = self.user_settings.get(section)
            layer.pop(key, None)
            self.user_settings.put(section, layer)
        else:
            assert s is not None
            layer = dict(s.settings.get(section, {}))
            old = layer.pop(key, None)
            s.settings[section] = layer
            self.store.put_settings(s, section)
            if old is not None:
                self._log(s, "setting", f"{section}/{key}", old, None)
        self._settings_changed(section)
        return section_view(info, model, self.user_settings.get(section), self._session_layer(
            s or (self.open.get(sid) if sid else None), section))

    # ----------------------------------------------------------- page context, inputs, change log (spec 21)

    def _settings_for(self, strategy: Strategy, s: SessionData | None) -> BaseModel | None:
        model = type(strategy).Settings
        if model is None:
            return None
        section = strategy_section_id(strategy.id)
        view = section_view(SectionInfo(id=section, title=""), model, self.user_settings.get(section),
                            s.settings.get(section, {}) if s else {})
        try:
            return model.model_validate(view.effective)
        except Exception:
            return model()

    def _ctx(self, s: SessionData, period_id: str) -> PageContext:
        return PageContext(settings=self._settings_for(s.strategy, s), inputs=dict(s.inputs.get(period_id, {})))

    def _rebuild_pages(self, s: SessionData, period_id: str | None = None) -> None:
        """Pages again from the strategy, with the session's settings and the period's inputs."""
        pids = [period_id] if period_id else list(s.periods)
        for pid in pids:
            s.pages[pid] = build_pages(s.strategy, s.params, s.periods[pid], self._ctx(s, pid))

    def _settings_changed(self, section: str) -> None:
        """A strategy's settings changed: rebuild the pages of its open sessions (ranges may differ).
        `pages_changed` says whether any page actually differs, so front ends reload only then:
        most settings (a chart's pixels per pip, say) don't change pages at all."""
        self.pages_changed = False
        for s in self.open.values():
            if section == strategy_section_id(s.strategy.id):
                before = {pid: p.model_dump(mode="json") for pid, p in s.pages.items()}
                try:
                    self._rebuild_pages(s)
                except Exception:
                    pass
                if any(s.pages[pid].model_dump(mode="json") != before.get(pid) for pid in s.pages):
                    self.pages_changed = True
                    s.table_cache.clear()

    def _log(self, s: SessionData, kind: str, key: str, old: Any, new: Any) -> None:
        entry = LogEntry(at=utcnow(), kind=kind, key=key, old=old, new=new)
        s.log.append(entry)
        self.store.put_log(s, entry)

    def session_log(self, sid: str) -> list[LogEntry]:
        """Changes to the session, newest first."""
        return list(reversed(self._session(sid).log))

    def set_input(self, sid: str, period_id: str, key: str, value: str | None) -> dict[str, Any]:
        """Set (or clear, with None/"") a row call of a period. Analysis phase only.
        Returns {inputs, pages_changed}: page lists may depend on inputs (spec 21)."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        if s.status[period_id] is not PeriodStatus.PENDING:
            raise NavigationError("calls are locked once the period is revealed")
        call = next((r.call for r in s.pages[period_id].all_rows() if r.call and r.call.key == key), None)
        if call is None:
            raise KeyError(f"period '{period_id}' has no call '{key}'")
        if value and value not in {o.value for o in call.options}:
            raise ValueError(f"'{value}' is not an option of '{key}'")
        current = s.inputs.setdefault(period_id, {})
        if value:
            current[key] = value
        else:
            current.pop(key, None)
        self.store.put_input(s, period_id, key)
        before = [(p.id, [r.id for r in p.rows]) for p in s.pages[period_id].analysis]
        self._rebuild_pages(s, period_id)
        after = [(p.id, [r.id for r in p.rows]) for p in s.pages[period_id].analysis]
        for k in [k for k in s.table_cache if k[0] == period_id]:
            del s.table_cache[k]
        return {"inputs": dict(current), "pages_changed": before != after}

    def _chart_state(self, s: SessionData, period_id: str, row_id: str, side: Side, spec) -> dict[str, Any]:
        """A chart's state as shown: what was saved, with the strategy-owned keys from the current
        strategy (so changed settings apply to every period) and the interval among its choices."""
        saved = s.panel_state.get((period_id, row_id, side.value))
        if saved is None:
            return spec.state
        state = {**saved, **{k: spec.state[k] for k in STRATEGY_OWNED_CHART_KEYS if k in spec.state}}
        choices = spec.state.get("choices") or {}
        if not choices or state.get("interval") not in choices:
            state["interval"] = spec.state["interval"]
        return state

    def strategy_settings(self, sid: str) -> BaseModel | None:
        s = self._session(sid)
        return self._strategy_settings(s) if type(s.strategy).Settings else None

    def bound_settings(self, sid: str, period_id: str, row_id: str, side: Side) -> dict[str, Any]:
        """{bound, bindings} for one panel, after a setting changed (front ends refresh without reloading)."""
        s = self._session(sid)
        bound, bindings = self._bound(s, self._row(s, period_id, row_id), side)
        return {"bound": bound, "bindings": bindings}

    def _strategy_settings(self, s: SessionData) -> BaseModel:
        model = type(s.strategy).Settings
        assert model is not None
        section = strategy_section_id(s.strategy.id)
        view = section_view(SectionInfo(id=section, title=""), model, self.user_settings.get(section),
                            s.settings.get(section, {}))
        return model.model_validate(view.effective)

    def _section(self, section: str):
        sections = collect_sections(self.strategies)
        if section not in sections:
            raise KeyError(f"unknown settings section '{section}'")
        return sections[section]

    @staticmethod
    def _session_scoped(s: SessionData, section: str) -> bool:
        return section.startswith("plugin:") or section == strategy_section_id(s.strategy.id)

    def _session_layer(self, s: SessionData | None, section: str) -> dict[str, Any] | None:
        if s is None or not self._session_scoped(s, section):
            return None
        return s.settings.get(section, {})

    def _scope_session(self, section: str, scope: Scope, sid: str | None) -> SessionData | None:
        if scope == "user":
            return None
        if not sid:
            raise ValueError("no session is open")
        s = self._session(sid)
        if not self._session_scoped(s, section):
            raise ValueError("this section can't be set per session")
        return s

    # ----------------------------------------------------------- internals

    def _session(self, sid: str) -> SessionData:
        try:
            return self.open[sid]
        except KeyError:
            raise KeyError(f"session '{sid}' is not open") from None

    @staticmethod
    def _note(s: SessionData, key: NoteKey) -> NoteRecord:
        return s.notes.get(key) or NoteRecord()

    @staticmethod
    def _current(s: SessionData) -> str | None:
        return next((pid for pid in s.order if s.status[pid] is not PeriodStatus.COMPLETE), None)

    def _require_reachable(self, s: SessionData, period_id: str) -> None:
        if period_id not in s.status:
            raise KeyError(f"unknown period '{period_id}'")
        if s.status[period_id] is not PeriodStatus.COMPLETE and period_id != self._current(s):
            raise NavigationError("periods ahead of the current one can't be opened")

    @staticmethod
    def _locked(s: SessionData, period_id: str, side: Side) -> bool:
        status = s.status[period_id]
        if side is Side.ANALYSIS:
            return status is not PeriodStatus.PENDING
        return status is PeriodStatus.COMPLETE

    @staticmethod
    def _panel_type(s: SessionData, row_id: str, side: Side) -> str:
        """A row id's panel type for a side (the same in every period; validated at creation)."""
        for pid in s.order:
            for row in s.rows_of(pid):
                if row.id == row_id and row.spec(side) is not None:
                    return row.spec(side).type
        raise KeyError(f"no row '{row_id}' with a {side.value} panel")

    @staticmethod
    def _row(s: SessionData, period_id: str, row_id: str) -> PanelRow:
        for row in s.rows_of(period_id):
            if row.id == row_id:
                return row
        raise KeyError(f"period '{period_id}' has no row '{row_id}'")

    def _panel_view(self, s: SessionData, period_id: str, row: PanelRow, side: Side) -> PanelView | None:
        spec = row.spec(side)
        if spec is None:
            return None
        ptype = PANEL_TYPES[spec.type]
        settings = ptype.Settings.model_validate(s.panel_settings.get((row.id, side.value), {}))
        state = (self._chart_state(s, period_id, row.id, side, spec) if spec.type == "chart"
                 else s.panel_state.get((period_id, row.id, side.value), spec.state))
        status = s.status[period_id]
        visible = side is Side.ANALYSIS or status is not PeriodStatus.PENDING
        carried: list[dict[str, Any]] = []
        if side is Side.REVEAL and visible and spec.type == "chart" and row.analysis.type == "chart":
            analysis_state = s.panel_state.get((period_id, row.id, Side.ANALYSIS.value), row.analysis.state)
            carried = list(analysis_state.get("drawings", []))
        imported: list[dict[str, Any]] = []
        imports: dict[str, Any] = {}
        if visible and spec.type == "chart":
            imported, imports = self._imports(s, period_id, row.id, side, settings, state)
        bound, bindings = self._bound(s, row, side)
        return PanelView(type=spec.type, state=state if visible else {}, settings=settings.model_dump(mode="json"),
                         bound=bound, bindings=bindings,
                         locked=self._locked(s, period_id, side), visible=visible, carried=carried,
                         imported=imported, imports=imports)

    def _imports(self, s: SessionData, period_id: str, row_id: str, side: Side, settings: BaseModel,
                 state: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Drawings of the same row from the N closest earlier periods (spec 11, "Earlier drawings").

        Earlier = cutoff at or before this period's, analysis done (analyzed or complete), so nothing
        can show prices past this cutoff even in shuffled sessions. Only each period's own drawings are
        used (never what it imported itself), and nothing here is saved into this period.
        """
        override = state.get("import_periods")
        n = override if isinstance(override, int) else getattr(settings, "import_periods", 0)
        with_reveal = bool(getattr(settings, "import_reveal", False))
        cutoff = s.periods[period_id].cutoff
        earlier = sorted((q for q in s.periods if q != period_id and s.periods[q].cutoff <= cutoff
                          and s.status[q] is not PeriodStatus.PENDING),
                         key=lambda q: s.periods[q].cutoff, reverse=True)[:n]
        out: list[dict[str, Any]] = []
        for age, q in enumerate(earlier, start=1):
            sides = [Side.ANALYSIS] + ([Side.REVEAL] if with_reveal else [])
            for sd in sides:
                for d in (s.panel_state.get((q, row_id, sd.value)) or {}).get("drawings", []):
                    out.append({**d, "id": f"imp-{q}-{sd.value}-{d['id']}"[:80],
                                "src": {"period": q, "label": s.periods[q].label, "age": age, "side": sd.value}})
        info = {"periods": n, "override": isinstance(override, int),
                "row_default": getattr(settings, "import_periods", 0), "with_reveal": with_reveal,
                "sources": [{"period": q, "label": s.periods[q].label} for q in earlier]}
        return out, info

    def imported_drawings(self, sid: str, period_id: str, row_id: str, side: Side) -> dict[str, Any]:
        """{imported, imports} for one chart panel, after its import settings changed."""
        s = self._session(sid)
        self._require_reachable(s, period_id)
        row = self._row(s, period_id, row_id)
        spec = row.spec(side)
        if spec is None or spec.type != "chart":
            return {"imported": [], "imports": {}}
        settings = PANEL_TYPES[spec.type].Settings.model_validate(s.panel_settings.get((row.id, side.value), {}))
        state = s.panel_state.get((period_id, row.id, side.value), spec.state)
        imported, imports = self._imports(s, period_id, row.id, side, settings, state)
        return {"imported": imported, "imports": imports}

    def _bound(self, s: SessionData, row: PanelRow, side: Side) -> tuple[dict[str, Any], dict[str, str]]:
        keys = s.strategy.setting_bindings(row, side)
        if not keys or type(s.strategy).Settings is None:
            return {}, {}
        effective = self._strategy_settings(s).model_dump(mode="json")
        section = strategy_section_id(s.strategy.id)
        return ({k: effective.get(v) for k, v in keys.items()},
                {k: f"{section}/{v}" for k, v in keys.items()})

    @staticmethod
    def _orphans(s: SessionData, period_id: str) -> dict[str, bool]:
        """Row ids with user content in this period that the strategy no longer produces.

        Value: whether saved panel state exists (notes are shown; drawings are kept, not shown).
        """
        known = {r.id for r in s.rows_of(period_id)}
        out: dict[str, bool] = {}
        for (pid, rid, _phase), note in s.notes.items():
            if pid == period_id and rid and rid not in known and note.text.strip():
                out.setdefault(rid, False)
        for (pid, rid, _side) in s.panel_state:
            if pid == period_id and rid not in known:
                out[rid] = True
        return out

    def _row_view(self, s: SessionData, period_id: str, row: PanelRow, page: str) -> RowView:
        return RowView(
            id=row.id, title=row.title, page=page,
            default_height=row_default_height(row.default_height, row.analysis.type),
            analysis=self._panel_view(s, period_id, row, Side.ANALYSIS),
            reveal=self._panel_view(s, period_id, row, Side.REVEAL),
            analysis_prompt=row.analysis_prompt, reveal_prompt=row.reveal_prompt,
            analysis_notes=self._note(s, (period_id, row.id, "analysis")).text,
            reveal_notes=self._note(s, (period_id, row.id, "reveal")).text,
            analysis_edited_after_reveal=self._note(s, (period_id, row.id, "analysis")).edited_after_reveal_at,
            layout=s.layout.get(row.id, RowLayout()),
            call=row.call,
        )

    def _period_view(self, s: SessionData, period_id: str) -> PeriodView:
        period = s.periods[period_id]
        status = s.status[period_id]
        pages: PeriodPages = s.pages[period_id]
        rows: list[RowView] = []
        for page in pages.analysis:
            rows += [self._row_view(s, period_id, r, page.id) for r in page.rows]
        rows += [self._row_view(s, period_id, r, SUMMARY) for r in pages.summary.rows]
        orphans = self._orphans(s, period_id)
        for rid, has_state in orphans.items():
            note = self._note(s, (period_id, rid, "analysis"))
            rows.append(RowView(
                id=rid, title=rid, page=OTHER, default_height=row_default_height(None, "chart"),
                analysis=None, reveal=None, analysis_prompt=None, reveal_prompt=None,
                analysis_notes=note.text, reveal_notes=self._note(s, (period_id, rid, "reveal")).text,
                analysis_edited_after_reveal=note.edited_after_reveal_at,
                layout=s.layout.get(rid, RowLayout()), orphan_has_state=has_state,
            ))
        by_page: dict[str, list[RowView]] = {}
        for r in rows:
            by_page.setdefault(r.page, []).append(r)

        progress = s.page_progress.get(period_id) or PageProgress()
        revealed = status is not PeriodStatus.PENDING
        period_notes = self._note(s, (period_id, "", "analysis")).text
        period_reveal_notes = self._note(s, (period_id, "", "reveal")).text

        def info(pid: str, title: str, kind: str) -> PageInfo:
            page_rows = by_page.get(pid, [])
            has = any(r.analysis_notes.strip() or r.reveal_notes.strip() for r in page_rows)
            if kind == "summary":
                has = has or bool(period_notes.strip())
            if kind == "reveal":
                has = bool(period_reveal_notes.strip()) or any(r.reveal_notes.strip() for r in rows)
            return PageInfo(id=pid, title=title, kind=kind, row_ids=[r.id for r in page_rows],
                            visited=pid in progress.visited, has_notes=has)

        page_infos = [info(p.id, p.title, "analysis") for p in pages.analysis]
        if orphans:
            page_infos.append(info(OTHER, "Other", "other"))
        page_infos.append(info(SUMMARY, pages.summary.title, "summary"))
        page_infos.append(info(REVEAL, "Reveal", "reveal"))

        valid = {p.id for p in page_infos if p.kind != "reveal" or revealed}
        current = progress.current if progress.current in valid else (REVEAL if revealed else pages.analysis[0].id)

        sections = [RevealSection(id=p.id, title=p.title, row_ids=[r.id for r in p.rows]) for p in pages.analysis]
        if pages.summary.rows:
            sections.append(RevealSection(id=SUMMARY, title=pages.summary.title,
                                          row_ids=[r.id for r in pages.summary.rows]))
        if orphans:
            sections.append(RevealSection(id=OTHER, title="Other", row_ids=list(orphans)))

        grid = pages.summary.grid
        return PeriodView(
            id=period_id, label=period.label, position=s.order.index(period_id) + 1, total=len(s.order),
            status=status, phase=Phase.ANALYSIS if status is PeriodStatus.PENDING else Phase.REVEAL,
            is_current=period_id == self._current(s), cutoff=period.cutoff,
            analysis_start=period.analysis.start,
            reveal_end=period.reveal.end if revealed else period.cutoff,
            rows=rows, pages=page_infos, current_page=current, allow_early_reveal=pages.allow_early_reveal,
            summary=SummaryView(
                title=pages.summary.title, columns=grid.columns, min_cell_width=grid.min_cell_width,
                cell_height=grid.cell_height,
                cells=[GridCellView(row=c.row, col_span=c.col_span, row_span=c.row_span) for c in pages.grid_cells()],
                row_ids=[r.id for r in pages.summary.rows], show_row_notes=pages.summary.show_row_notes),
            reveal_sections=sections,
            analysis_notes=period_notes,
            reveal_notes=period_reveal_notes,
            analysis_edited_after_reveal=self._note(s, (period_id, "", "analysis")).edited_after_reveal_at,
            bookmarked=self._period_bookmark(s, period_id) is not None,
            bookmark_label=(self._period_bookmark(s, period_id) or Bookmark(id=0, address="", period_id="",
                                                                            created_at=utcnow())).label,
            backlink_count=len(self.backlinks(s.id, period_id)),
            ui=dict(s.ui), inputs=dict(s.inputs.get(period_id, {})),
        )


def _years_text(years: list[int]) -> str:
    """[2010, 2011, 2012, 2015] -> "2010–2012, 2015"."""
    runs: list[list[int]] = []
    for y in years:
        if runs and y == runs[-1][-1] + 1:
            runs[-1].append(y)
        else:
            runs.append([y])
    return ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]}–{r[-1]}" for r in runs)
