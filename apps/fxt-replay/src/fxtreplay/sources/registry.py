"""The sources the user has set up, saved in one JSON file, and the types they can choose from."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from ..names import free_slug, slugify, write_text
from ..plugins import LoadedPlugin, load_plugins
from .base import Source, SourceConfig, SourceError, SourceType
from .lake import default_lake

# What the sources of the first run were called before 2026-12-30, and what the user may have called one after.
_OLD_NAMES = {("synthetic", "Made-up prices"): "fxt:synthetic", ("fxt-lake", "My lake"): "fxt:lake",
              ("fxt-lake", "fxt data lake"): "fxt:lake", ("dukascopy", "Dukascopy"): "dukascopy-python"}
_CONFIGS = TypeAdapter(list[SourceConfig])


class Sources:
    def __init__(self, path: Path, plugins: Path | None = None, cache: Path | None = None):
        """`plugins` is the folder with the user's own; `cache` is where the types that download get theirs."""
        self.path = path
        self.cache = cache or path.parent / "cache"
        self.warning: str | None = None
        self.types: dict[str, SourceType] = {}
        self.plugins: list[LoadedPlugin] = []
        self._folder = plugins
        self.load_plugins()
        self._configs = self._load()

    def load_plugins(self) -> None:
        """Again, for what changed in the folder. Sources that are open go on with what they have."""
        self.plugins = load_plugins(self._folder, self.plugins)
        self.types = {t.id: t for p in self.plugins for t in p.source_types}

    def register(self, source_type: SourceType) -> None:
        if source_type.id in self.types:
            raise ValueError(f"source type '{source_type.id}' is already registered")
        self.types[source_type.id] = source_type

    def _load(self) -> list[SourceConfig]:
        if not self.path.exists():                          # the first run
            found = [SourceConfig(id="made-up", name="fxt:synthetic", type="synthetic")]
            lake = default_lake()
            if lake is not None and (lake / "derived").is_dir():
                found.insert(0, SourceConfig(id="lake", name="fxt:lake", type="fxt-lake"))
            return found
        try:
            saved = _CONFIGS.validate_json(self.path.read_bytes())
            return [c.model_copy(update={"name": _OLD_NAMES.get((c.type, c.name), c.name)}) for c in saved]
        except (ValidationError, OSError) as exc:
            # Keep the broken file: the next save would otherwise overwrite it.
            backup = self.path.with_suffix(".broken.json")
            self.path.replace(backup)
            self.warning = f"The list of sources was unreadable and is now {backup.name}: {str(exc).splitlines()[0]}"
            return []

    def _save(self) -> None:
        write_text(self.path, json.dumps(_CONFIGS.dump_python(self._configs, mode="json"), indent=4))

    # ------------------------------------------------------------------

    @property
    def configs(self) -> list[SourceConfig]:
        return list(self._configs)

    def get(self, source_id: str) -> SourceConfig | None:
        return next((c for c in self._configs if c.id == source_id), None)

    def current(self, saved: SourceConfig) -> SourceConfig:
        """A session's source with the name it has now, and still its own settings."""
        now = self.get(saved.id)
        return saved.model_copy(update={"name": now.name}) if now and now.type == saved.type else saved

    def origin(self, config: SourceConfig) -> str:
        """"local", "web", or "" if its type doesn't say."""
        return getattr(self.types.get(config.type), "origin", None) or ""

    def add(self, name: str, type: str, params: dict) -> SourceConfig:
        config = SourceConfig(id=free_slug(name, {c.id for c in self._configs}), name=name.strip(), type=type,
                              params=self._valid(type, params))
        self._configs.append(config)
        self._save()
        return config

    def update(self, source_id: str, name: str, params: dict) -> SourceConfig:
        for n, c in enumerate(self._configs):
            if c.id == source_id:
                self._configs[n] = c.model_copy(update={"name": name.strip(), "params": self._valid(c.type, params)})
                self._save()
                return self._configs[n]
        raise SourceError(f"There is no source '{source_id}'.")

    def remove(self, source_id: str) -> None:
        self._configs = [c for c in self._configs if c.id != source_id]
        self._save()

    def _type(self, type: str) -> SourceType:
        if type not in self.types:
            raise SourceError(f"Nothing here can read sources of the type '{type}'. Is a plugin missing?")
        return self.types[type]

    def _valid(self, type: str, params: dict) -> dict:
        """Only what differs from the defaults is kept."""
        try:
            return self._type(type).Params.model_validate(params).model_dump(mode="json", exclude_defaults=True)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise SourceError(f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from None

    def open(self, config: SourceConfig) -> Source:
        t = self._type(config.type)
        params = t.Params.model_validate(self._valid(config.type, config.params))
        try:
            return t.open(config.name, params, self.cache / slugify(config.type))
        except SourceError:
            raise
        except Exception as exc:                            # a plugin's own code
            raise SourceError(f"{config.name} can't be opened. {type(exc).__name__}: {exc}") from exc

    def problem(self, saved: SourceConfig) -> str | None:
        """How a session's source differs from what is set up now: "missing", "changed" or None."""
        now = self.get(saved.id)
        if now is None or now.type != saved.type:
            return "missing"
        return None if now.params == saved.params else "changed"
