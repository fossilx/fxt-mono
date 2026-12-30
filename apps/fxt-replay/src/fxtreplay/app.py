"""ReplayApp: the sources and sessions on this computer, and what the home screen does with them. No Qt."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from fxtcharts import Instrument as ChartInstrument
from fxtcharts.indicators import catalog, set_added

from .names import free_slug, slugify
from .plugins import PluginError
from .sessions import (
    ChartChoice, ReplaySession, SessionError, SessionFolder, SessionSpec, SourceUse, symbol_id,
)
from .sessions.data import Addition, SessionData, chart_instrument, range_of, read_candles, wanted
from .sources import (
    Cancelled, ChartData, Report, Source, SourceConfig, SourceError, Sources, SymbolInfo, TradePrices, Wanted,
    WithBroker, needs_prices,
)
from .trading import Instrument, conversion_symbols, missing_rates

EXAMPLE = Path(__file__).parent / "examples" / "trend_band.py"


class ReplayApp:
    def __init__(self, config_dir: Path, data_dir: Path):
        self.plugins_dir = config_dir / "plugins"
        self.sources = Sources(config_dir / "sources.json", self.plugins_dir, data_dir / "cache")
        self._use_indicators()
        self.sessions = SessionFolder(data_dir / "sessions")
        self._symbols: dict[str, tuple[SourceConfig, list[SymbolInfo]]] = {}      # for search()

    # ------------------------------------------------------------------ plugins

    def _use_indicators(self) -> None:
        set_added(i for p in self.sources.plugins for i in p.indicators)

    def reload_plugins(self) -> None:
        self.sources.load_plugins()
        self._use_indicators()
        self._symbols.clear()

    def new_indicator(self, title: str) -> Path:
        """Write a plugin to start from: the example, under this title. Raises OSError or PluginError."""
        title = " ".join(title.replace('"', "'").replace("\\", "").split())
        if not title:
            raise PluginError("Give the indicator a name.")
        used = {i["id"] for i in catalog()}
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        indicator_id = free_slug(title, used | {p.stem.replace("_", "-") for p in self.plugins_dir.iterdir()})
        text = EXAMPLE.read_text(encoding="utf-8")
        for old, new in (('"trend-band"', f'"{indicator_id}"'), ('"Trend band"', f'"{title}"'), ('"Band"', f'"{title}"')):
            text = text.replace(old, new)
        file = self.plugins_dir / f"{indicator_id.replace('-', '_')}.py"
        file.write_text(text, encoding="utf-8")
        return file

    # ------------------------------------------------------------------ sources

    def _choice(self, config: SourceConfig, s: SymbolInfo) -> dict[str, Any]:
        return {"id": symbol_id(config.id, s.symbol), "symbol": s.symbol, "source": config.id, "sourceName": config.name,
                "origin": self.sources.origin(config), "description": s.description, "resolution": s.resolution,
                "years": list(s.years or ())}

    def test(self, type: str, params: dict[str, Any]) -> str:
        """Open a source with these settings and say what is in it; raises SourceError."""
        symbols = self.sources.open(SourceConfig(id="test", name="test", type=type, params=params)).symbols()
        if not symbols:
            raise SourceError("It opened, but it has no symbols.")
        years = [y for s in symbols for y in s.years or ()]
        return f"{len(symbols)} symbols" + (f", {min(years)} to {max(years)}" if years else "")

    def _opened(self, source_id: str) -> tuple[SourceConfig, Source]:
        config = self.sources.get(source_id)
        if config is None:
            raise SourceError("Choose a source.")
        return config, self.sources.open(config)

    def _trading(self, source_id: str, prices_id: str = "") -> tuple[SourceConfig, Source, SourceConfig | None]:
        """The source to trade on. If that is a broker without prices, the one that has them, and the broker."""
        config, source = self._opened(source_id)
        if not needs_prices(source):
            return config, source, None
        if not prices_id:
            raise SourceError(f"{config.name} has no prices of its own. Choose a source to take them from.")
        prices_config, prices = self._opened(prices_id)
        return prices_config, WithBroker(source, prices), config

    def price_sources(self, source_id: str) -> list[str]:
        """If this one is a broker without prices, the ids of the sources that it could use; else none."""
        if not needs_prices(self._opened(source_id)[1]):
            return []
        out = []
        for config in self.sources.configs:
            try:
                if isinstance(self.sources.open(config), TradePrices):
                    out.append(config.id)
            except SourceError:
                pass
        return out

    def choices(self, source_id: str, prices_id: str = "") -> dict[str, Any]:
        """What a new session that trades on this source can choose from."""
        config, source, broker = self._trading(source_id, prices_id)
        symbols = _tradable(source)
        if not symbols and broker:
            raise SourceError(f"{config.name} has nothing that {broker.name} trades.")
        if not symbols:
            raise SourceError(f"{config.name} has nothing that can be traded. Use it for reference in another session.")
        return {
            "symbols": [self._choice(config, s) for s in symbols],
            "currencies": sorted({c for s in symbols for c in s.instrument().currencies}),
            "downloads": source.downloads,
        }

    def search(self, text: str, skip: str = "", limit: int = 40) -> dict[str, Any]:
        """Symbols of any source but `skip` that look like `text`, the best matches first."""
        text = text.strip()
        found: list[tuple[int, SourceConfig, SymbolInfo]] = []
        problems = []
        for config in self.sources.configs if text else ():
            if config.id == skip:
                continue
            if self._symbols.get(config.id, (None,))[0] != config:
                try:
                    self._symbols[config.id] = config, self.sources.open(config).symbols()
                except SourceError as exc:
                    problems.append(f"{config.name}: {exc}")
                    continue
            for s in self._symbols[config.id][1]:
                if (rank := match(text, s.symbol, s.description)) is not None:
                    found.append((rank, config, s))
        found.sort(key=lambda f: f[0])
        return {"symbols": [self._choice(config, s) for _, config, s in found[:limit]], "problems": problems}

    def missing_rates(self, source_id: str, currency: str, prices_id: str = "") -> list[str]:
        """Currencies the source can't convert to the account's."""
        return missing_rates(_instruments(self._trading(source_id, prices_id)[1]), currency)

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
        config, source, broker = self._trading(str(form["source"]), str(form.get("prices", "")))
        charts = [c["symbol"] for c in form["charts"]]
        picked = [*charts, *form.get("symbols", ())]
        try:
            spec = SessionSpec(
                name=name, slug=slug, start=int(start.timestamp()),
                end=int((end + timedelta(days=1)).timestamp()),              # the last day is included
                trading=SourceUse(source=config), broker=broker, references=self._references(config.id, picked),
                history_days=int(form["history_days"]), rows=int(form["rows"]), cols=int(form["cols"]),
                charts=form["charts"], account=form["account"])
        except ValidationError as exc:
            raise SessionError(_readable(exc)) from None
        chosen = _symbols(config.id, form.get("trade", ()))
        if source.downloads or chosen:
            picked = [*picked, *(symbol_id(config.id, s) for s in chosen)]
            spec.trading.symbols = _with_conversions(source, _symbols(config.id, picked), spec.account.currency)
        opened, _ = self._open_sources(spec)
        data = SessionData(spec, opened)                                     # complains if a chart can't be shown
        for chart in spec.charts:
            if chart.symbol in data.tradable and not source.downloads:
                data.bars(chart.symbol)                                      # and if the dates have no prices
        self.sessions.create(spec).close()
        return slug

    def _references(self, trading: str, picked: Iterable[str], old: Iterable[SourceUse] = ()) -> list[SourceUse]:
        """`picked` has symbols by their id; those of the trading source are left out."""
        configs = {use.source.id: use.source for use in old}
        out = []
        for source_id in dict.fromkeys(p.partition(":")[0] for p in picked):
            if source_id == trading:
                continue
            config = configs.get(source_id) or self.sources.get(source_id)
            if config is None:
                raise SourceError(f"There is no source '{source_id}'.")
            out.append(SourceUse(source=config, symbols=_symbols(source_id, picked)))
        return out

    def picked(self, spec: SessionSpec) -> dict[str, Any]:
        """The symbols that were chosen for a session one by one, to change them."""
        out = []
        for use in spec.uses:
            known: dict[str, SymbolInfo] = {}
            try:
                known = {s.symbol: s for s in self.sources.open(use.source).symbols()} if use.symbols else {}
            except SourceError:
                pass                                                         # its symbols can still be taken out
            out += [self._choice(use.source, known.get(s) or SymbolInfo(s, "Not available")) for s in use.symbols or ()]
        return {"trading": spec.trading.source.id, "downloads": spec.trading.symbols is not None, "symbols": out}

    def change_symbols(self, slug: str, picked: list[str]) -> None:
        """Set a session's reference symbols, and add to the ones it trades if its trading source downloads."""
        file = self.sessions.open(slug)
        try:
            spec = file.spec
            use, trading = spec.trading, spec.trading.source
            source = self._open_sources(spec)[0][trading.id]
            if use.symbols is not None:                                      # none are removed: they may have trades
                new = [*use.symbols, *_symbols(trading.id, picked)]
                use = SourceUse(source=trading, symbols=_with_conversions(source, new, spec.account.currency))
            references = self._references(trading.id, picked, spec.references)
            # A chart whose symbol is gone gets one to trade.
            left = {symbol_id(r.source.id, s) for r in references for s in r.symbols or ()}
            own = [c.symbol for c in spec.charts if c.symbol.startswith(f"{trading.id}:")]
            instead = own[0] if own else symbol_id(trading.id, (use.symbols or [i.symbol for i in _instruments(source)])[0])
            charts = [c if c.symbol in own or c.symbol in left else ChartChoice(symbol=instead, timeframe=c.timeframe)
                      for c in spec.charts]
            file.save_spec(spec.model_copy(update={"trading": use, "references": references, "charts": charts}))
        finally:
            file.close()

    def _spec(self, slug: str) -> SessionSpec:
        file = self.sessions.open(slug)
        try:
            return file.spec
        finally:
            file.close()

    def source_problem(self, slug: str) -> str | None:
        """"changed" or "missing" when one of the session's sources isn't what it was; see Sources.problem."""
        found = {self.sources.problem(config) for config in self._spec(slug).configs}
        return "changed" if "changed" in found else "missing" if "missing" in found else None

    # ------------------------------------------------------------------ opening

    def _open_sources(self, spec: SessionSpec) -> tuple[dict[str, Source], list[str]]:
        """The sources by id, and what is wrong with references that can't be opened."""
        out, problems = {}, []
        for use in spec.uses:
            try:
                out[use.source.id] = self.sources.open(use.source)
                if use is spec.trading and spec.broker:
                    out[use.source.id] = WithBroker(self.sources.open(spec.broker), out[use.source.id])
            except SourceError as exc:
                if use is spec.trading:
                    raise
                problems.append(str(exc))
        return out, problems

    def to_open(self, slug: str, *, new_settings: bool = False) -> SessionSpec:
        """The session's settings; `new_settings` gives its sources the ones they have today."""
        spec = self._spec(slug)
        return self.current(spec, new_settings=new_settings)

    def current(self, spec: SessionSpec, *, new_settings: bool = False) -> SessionSpec:
        """With the names its sources have today, and if asked, their settings."""
        def renew(config: SourceConfig) -> SourceConfig:
            now = self.sources.get(config.id)
            same = now is not None and now.type == config.type
            return now if new_settings and same else self.sources.current(config)

        def renew_use(use: SourceUse) -> SourceUse:
            return use.model_copy(update={"source": renew(use.source)})
        return spec.model_copy(update={
            "trading": renew_use(spec.trading), "references": [*map(renew_use, spec.references)],
            "broker": spec.broker and renew(spec.broker)})

    def downloads(self, spec: SessionSpec) -> bool:
        """Whether prepare() may have something to do."""
        try:
            return any(s.downloads for s in self._open_sources(spec)[0].values())
        except SourceError:
            return False                                                     # open() will say what is wrong

    def prepare(self, spec: SessionSpec, report: Report) -> list[str]:
        """Fetch what the session lacks. Can take minutes, so run it in the background.

        Raises SourceError if the trading source fails, and Cancelled; returns what went wrong with the others.
        """
        sources, problems = self._open_sources(spec)
        needs = {id: w for id, w in wanted(spec).items() if id in sources and sources[id].downloads}
        for n, (id, w) in enumerate(needs.items()):
            source = sources[id]

            def part(done: float, text: str, n: int = n, name: str = source.name) -> None:
                report((n + min(1.0, max(0.0, done))) / len(needs), f"{name}: {text}")
            try:
                source.prepare(w, part)
            except Cancelled:
                raise
            except Exception as exc:                                         # a plugin's own code
                text = str(exc) if isinstance(exc, SourceError) else f"{source.name}: {type(exc).__name__}: {exc}"
                if id == spec.trading.source.id:
                    raise SourceError(text) from exc
                problems.append(text)
        return problems

    def open(self, slug: str, *, new_settings: bool = False) -> ReplaySession:
        """`new_settings` switches the session to its sources' settings of today; otherwise it keeps its own."""
        file = self.sessions.open(slug)
        try:
            spec = self.current(file.spec, new_settings=new_settings)
            session = ReplaySession(file, self._open_sources(spec)[0], spec)
            if new_settings:                                                 # only once it has opened
                file.save_spec(spec)
            return session
        except Exception:
            file.close()
            raise

    # ------------------------------------------------------------------ while a session is open

    def _source_of(self, session: ReplaySession, source_id: str) -> SourceConfig | None:
        """As the session has it, else as it is set up now."""
        own = next((use.source for use in session.spec.uses if use.source.id == source_id), None)
        return own or self.sources.get(source_id)

    def _open_for(self, session: ReplaySession, config: SourceConfig) -> Source:
        return session.data.sources.get(config.id) or self.sources.open(config)

    def library(self, session: ReplaySession) -> tuple[list[ChartInstrument], list[str]]:
        """What all sources have for charts, and what is wrong with those that can't tell. May take a while."""
        ids = [use.source.id for use in session.spec.uses]
        found, problems = [], []
        for source_id in dict.fromkeys([*ids, *(c.id for c in self.sources.configs)]):
            config = self._source_of(session, source_id)
            try:
                source = self._open_for(session, config)
                if isinstance(source, ChartData):
                    found += [chart_instrument(config.name, symbol_id(source_id, s.symbol), s) for s in source.symbols()]
            except Exception as exc:                                         # a plugin's own code
                text = str(exc) if isinstance(exc, SourceError) else f"{type(exc).__name__}: {exc}"
                problems.append(f"The symbols of {config.name} aren't available. {text}")
        return found, problems

    def name_of(self, session: ReplaySession, id: str) -> str:
        source_id, _, symbol = id.partition(":")
        config = self._source_of(session, source_id)
        return f"{symbol} from {config.name if config else source_id}"

    def fetch(self, session: ReplaySession, id: str, report: Report) -> Addition:
        """What `ReplaySession.add` needs to have this symbol too. Can take minutes, so run it in the background.

        Of the trading source it can be traded as well, so the pairs that convert its money come along.
        """
        source_id, _, symbol = id.partition(":")
        spec, config = session.spec, self._source_of(session, source_id)
        if config is None:
            raise SourceError(f"There is no source '{source_id}'.")
        source = self._open_for(session, config)
        infos = {s.symbol: s for s in source.symbols()}
        if symbol not in infos:
            raise SourceError(f"{config.name} has no {symbol}.")
        trading = source_id == spec.trading.source.id and isinstance(source, TradePrices)
        names = [symbol]
        if trading and infos[symbol].tradable:
            names = _with_conversions(source, names, spec.account.currency)
        names = [n for n in names if symbol_id(source_id, n) not in session.data.symbols]
        first, end = range_of(spec)
        if source.downloads:
            source.prepare([Wanted(n, first, end) for n in names], report)
        bars = [(infos[n], read_candles(source, infos[n], spec.start, end, first)) for n in names]
        return Addition(config, source, bars, trading)


def match(text: str, symbol: str, description: str) -> int | None:
    """How well what the user typed fits a symbol, 0 is best; None if it doesn't. "xauusd" finds XAU/USD, and
    "eusd" finds EURUSD: letters may be missing."""
    text = text.lower()
    typed, name = (re.sub(r"[\W_]", "", t.lower()) for t in (text, symbol))
    if typed and name.startswith(typed):
        return 0
    if typed and typed in name:
        return 1
    if text in f"{symbol} {description}".lower():
        return 2
    rest = iter(name)
    return 3 if len(typed) > 1 and all(c in rest for c in typed) else None


def _symbols(source_id: str, picked: Iterable[str]) -> list[str]:
    """Which of the ids are of this source, without its name."""
    return list(dict.fromkeys(p.partition(":")[2] for p in picked if p.startswith(f"{source_id}:")))


def _tradable(source: Source) -> list[SymbolInfo]:
    return [s for s in source.symbols() if s.tradable] if isinstance(source, TradePrices) else []


def _instruments(source: Source) -> list[Instrument]:
    return [s.instrument() for s in _tradable(source)]


def _with_conversions(source: Source, symbols: list[str], currency: str) -> list[str]:
    """`symbols` and the pairs that convert their money to the account's."""
    every = _instruments(source)
    used = {c for i in every if i.symbol in symbols for c in i.currencies}
    return list(dict.fromkeys([*symbols, *(s for c in sorted(used) for s in conversion_symbols(every, c, currency) or ())]))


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
