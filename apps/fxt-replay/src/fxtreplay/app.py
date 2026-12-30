"""ReplayApp: the sources and sessions on this computer, and what the home screen does with them. No Qt."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from fxtcharts import LABELS
from fxtcharts.core.feed import timeframes_for

from .names import slugify
from .sessions import ReplaySession, SessionError, SessionFolder, SessionSpec
from .sessions.data import SessionData
from .sources import Source, SourceConfig, SourceError, Sources
from .trading import Instrument, missing_rates


class ReplayApp:
    def __init__(self, config_dir: Path, data_dir: Path):
        self.sources = Sources(config_dir / "sources.json")
        self.sessions = SessionFolder(data_dir / "sessions")

    # ------------------------------------------------------------------ sources

    def test(self, type: str, params: dict[str, Any]) -> str:
        """Open a source with these settings and say what is in it; raises SourceError."""
        symbols = self.sources.open(SourceConfig(id="test", name="test", type=type, params=params)).symbols()
        years = [y for s in symbols for y in s.years]
        if not years:
            raise SourceError("It opened, but it has no currency pairs.")
        return f"{len(symbols)} symbols, {min(years)} to {max(years)}"

    def _opened(self, source_id: str) -> tuple[SourceConfig, Source]:
        config = self.sources.get(source_id)
        if config is None:
            raise SourceError("Choose a source.")
        return config, self.sources.open(config)

    def choices(self, source_id: str) -> dict[str, Any]:
        """What a new session can choose from."""
        _, source = self._opened(source_id)
        symbols = source.symbols()
        return {
            "symbols": [s.symbol for s in symbols],
            "years": {s.symbol: list(s.years) for s in symbols},
            "timeframes": [{"value": t, "label": LABELS[t]} for t in timeframes_for(source.resolution)],
            "currencies": sorted({c for s in symbols for c in (s.base, s.quote)}),
        }

    def missing_rates(self, source_id: str, currency: str) -> list[str]:
        """Currencies the source can't convert to the account's."""
        _, source = self._opened(source_id)
        return missing_rates([Instrument(s.symbol, s.base, s.quote, s.digits) for s in source.symbols()], currency)

    # ------------------------------------------------------------------ sessions

    def free_slug(self, name: str) -> str:
        return self.sessions.free_slug(name)

    def create(self, form: Mapping[str, Any]) -> str:
        """Make a session from the form's values. Returns its slug; raises SessionError or SourceError."""
        name = str(form["name"]).strip()
        if not name:
            raise SessionError("Give the session a name.")
        slug = str(form.get("slug") or "").strip() or self.free_slug(name)
        if slug != slugify(slug):
            raise SessionError(f"The slug can have small letters, digits and dashes, like {slugify(slug)}.")
        if slug in self.sessions.slugs():
            raise SessionError(f"There is already a session with the slug {slug}.")
        start, end = parse_date(form["start"], "start"), parse_date(form["end"], "end")
        config, source = self._opened(str(form["source"]))
        try:
            spec = SessionSpec(
                name=name, slug=slug, source=config, start=int(start.timestamp()),
                end=int((end + timedelta(days=1)).timestamp()),              # the last day is included
                history_days=int(form["history_days"]), rows=int(form["rows"]), cols=int(form["cols"]),
                charts=form["charts"], account=form["account"])
        except ValidationError as exc:
            raise SessionError(_readable(exc)) from None
        data = SessionData(source, spec)
        for chart in spec.charts:
            data.bars(chart.symbol)                                          # complains if the dates have no prices
        self.sessions.create(spec).close()
        return slug

    def source_problem(self, slug: str) -> str | None:
        """"changed" or "missing" when the session's source isn't what it was; see Sources.problem."""
        file = self.sessions.open(slug)
        try:
            return self.sources.problem(file.spec.source)
        finally:
            file.close()

    def open(self, slug: str, *, new_settings: bool = False) -> ReplaySession:
        """`new_settings` switches the session to its source's settings of today; otherwise it keeps its own."""
        file = self.sessions.open(slug)
        try:
            spec = file.spec
            now = self.sources.get(spec.source.id) if new_settings else None
            session = ReplaySession(file, self.sources.open(now or spec.source))
            if now is not None:                                              # only once it has opened
                session.spec = spec.model_copy(update={"source": now})
                file.save_spec(session.spec)
            return session
        except Exception:
            file.close()
            raise


def parse_date(text: str, which: str) -> datetime:
    try:
        return datetime.strptime(str(text).strip(), "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        raise SessionError(f"Write the {which} date like 2024-03-15.") from None


def _readable(exc: ValidationError) -> str:
    first = exc.errors()[0]
    where = " ".join(str(p) for p in first["loc"] if not isinstance(p, int)).replace("_", " ")
    text = first["msg"].removeprefix("Value error, ")
    return f"{where.capitalize()}: {text[0].lower()}{text[1:]}" if where else text[0].upper() + text[1:] + "."
