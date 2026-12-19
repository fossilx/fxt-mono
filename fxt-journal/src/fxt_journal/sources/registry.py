"""Source instances and their open sources (spec 31). No Qt.

The registry merges the built-in `synthetic` instance, plugin presets and the user's instances,
opens an instance on first use (cached until it changes), and keeps secrets in a SecretStore.
User instances are persisted through the `persist` callback (app settings in the Qt app).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from ..core.address import SLUG_PATTERN, slugify
from ..core.data import BarSource
from .adapter import SourceAdapter
from .api import SOURCE_TYPES, SourceError, SourceInstance, SourceType
from .secrets import SecretStore
from .synthetic import SYNTHETIC_INSTANCE, SyntheticNative, SyntheticType


class SourceRegistry:
    def __init__(self, instances: list[SourceInstance] | None = None, types: dict[str, type[SourceType]] | None = None,
                 secrets: SecretStore | None = None, default: str = "synthetic",
                 persist: Callable[[list[SourceInstance], str], None] | None = None):
        self.types: dict[str, type[SourceType]] = {"synthetic": SyntheticType, **(types if types is not None else SOURCE_TYPES)}
        self.secrets = secrets or SecretStore(backend="memory")
        self._user: list[SourceInstance] = [i for i in (instances or []) if i.slug != "synthetic"]
        self.default = default
        self._persist = persist
        self._open: dict[str, SourceAdapter] = {}
        self._errors: dict[str, str] = {}

    @classmethod
    def single(cls, source: BarSource | None = None) -> SourceRegistry:
        """Only the `synthetic` instance, optionally backed by a given BarSource (tests, tools)."""
        reg = cls(types={})
        if source is not None:
            reg._open["synthetic"] = _Fixed(source)        # type: ignore[assignment]
        return reg

    # ---------------------------------------------------------------- listing

    def presets(self) -> list[SourceInstance]:
        out = []
        for t in self.types.values():
            try:
                for p in t().presets():
                    out.append(p.model_copy(update={"origin": "preset"}))
            except Exception:
                continue
        return out

    def instances(self) -> list[SourceInstance]:
        return [SYNTHETIC_INSTANCE, *self.presets(), *self._user]

    def instance(self, slug: str) -> SourceInstance | None:
        return next((i for i in self.instances() if i.slug == slug), None)

    def type_of(self, inst: SourceInstance) -> type[SourceType] | None:
        return self.types.get(inst.type)

    def params(self, inst: SourceInstance) -> BaseModel:
        t = self.type_of(inst)
        if t is None:
            raise SourceError(f"The data source type '{inst.type}' isn't available (its plugin isn't loaded)")
        try:
            return t.Params.model_validate(inst.params)
        except ValidationError as exc:
            raise SourceError(f"'{inst.name}' has invalid settings: {exc.errors()[0]['msg']}") from None

    def summary(self, inst: SourceInstance) -> str:
        t = self.type_of(inst)
        try:
            return t().summary(self.params(inst)) if t else ""
        except Exception:
            return ""

    # ---------------------------------------------------------------- opening

    def source(self, slug: str) -> BarSource:
        """The open source for an instance; raises SourceError with a readable reason."""
        if slug in self._open:
            return self._open[slug]
        inst = self.instance(slug)
        if inst is None:
            raise SourceError(f"There's no data source called '{slug}'")
        t = self.type_of(inst)
        if t is None:
            raise SourceError(f"The data source type '{inst.type}' isn't available (its plugin isn't loaded)")
        secrets = self.secrets.get_all(slug, t.secret_fields())
        # secret fields are filled into the params too, so a type can simply read params.password
        params = self.params(inst.model_copy(update={"params": {**inst.params, **secrets}}))
        try:
            native = t().open(params, secrets)
        except SourceError as exc:
            self._errors[slug] = str(exc)
            raise
        except Exception as exc:
            self._errors[slug] = f"{type(exc).__name__}: {exc}"
            raise SourceError(f"'{inst.name}' can't be opened: {exc}") from exc
        self._errors.pop(slug, None)
        adapter = SourceAdapter(native, cacheable=t.cacheable, name=inst.name)
        self._open[slug] = adapter
        return adapter

    def native(self, slug: str):
        src = self.source(slug)
        return getattr(src, "native_source", None)

    def inventory(self, slug: str):
        native = self.native(slug)
        return native.inventory() if native is not None else None

    def reopen(self, slug: str) -> None:
        src = self._open.pop(slug, None)
        if src is not None and hasattr(src, "native_source"):
            try:
                src.native_source.close()
            except Exception:
                pass

    def test(self, type_id: str, params: dict[str, Any], secrets: dict[str, str] | None = None) -> dict[str, Any]:
        """Open a configuration without saving it: {ok, problems, summary}."""
        t = self.types.get(type_id)
        if t is None:
            return {"ok": False, "problems": [f"Unknown source type '{type_id}'"], "summary": ""}
        try:
            p = t.Params.model_validate({**params, **(secrets or {})})
            native = t().open(p, secrets or {})
        except ValidationError as exc:
            e = exc.errors()[0]
            return {"ok": False, "problems": [f"{'.'.join(map(str, e['loc']))}: {e['msg']}"], "summary": ""}
        except Exception as exc:
            return {"ok": False, "problems": [str(exc)], "summary": ""}
        try:
            check = getattr(native, "check", None)
            problems = list(check()) if check else []
            describe = getattr(native, "describe", None)
            summary = describe() if describe else ""
        except Exception as exc:
            problems, summary = [str(exc)], ""
        finally:
            close = getattr(native, "close", None)
            if close:
                try:
                    close()
                except Exception:
                    pass
        return {"ok": not problems, "problems": problems, "summary": summary}

    # ---------------------------------------------------------------- editing (user instances)

    def _save(self) -> None:
        if self._persist:
            self._persist(list(self._user), self.default)

    def slug_problem(self, slug: str) -> str:
        if not SLUG_PATTERN.match(slug):
            return "Use lowercase letters, digits and dashes (not at the start or end), at most 48"
        if self.instance(slug) is not None:
            return f"There's already a data source called '{slug}'"
        return ""

    def unique_slug(self, name: str) -> str:
        base = slugify(name) or "source"
        slug, n = base, 2
        while self.instance(slug) is not None:
            slug = f"{base[:44]}-{n}"
            n += 1
        return slug

    def _clean(self, type_id: str, params: dict[str, Any]) -> dict[str, Any]:
        t = self.types.get(type_id)
        if t is None:
            raise ValueError(f"Unknown source type '{type_id}'")
        secret = set(t.secret_fields())
        try:
            p = t.Params.model_validate(params)
        except ValidationError as exc:
            e = exc.errors()[0]
            raise ValueError(f"{'.'.join(map(str, e['loc']))}: {e['msg']}") from None
        return {k: v for k, v in p.model_dump(mode="json").items() if k not in secret}

    def add(self, name: str, type_id: str, params: dict[str, Any], secrets: dict[str, str] | None = None,
            slug: str | None = None) -> SourceInstance:
        slug = slug or self.unique_slug(name)
        problem = self.slug_problem(slug)
        if problem:
            raise ValueError(problem)
        t = self.types.get(type_id)
        if t is None or type_id == "synthetic":
            raise ValueError(f"Can't add a source of type '{type_id}'")
        clean = self._clean(type_id, {**params, **(secrets or {})})
        inst = SourceInstance(slug=slug, name=name.strip() or slug, type=type_id, params=clean)
        for k, v in (secrets or {}).items():
            if k in t.secret_fields():
                self.secrets.set(slug, k, v)
        self._user.append(inst)
        self._save()
        return inst

    def _user_inst(self, slug: str) -> SourceInstance:
        for i in self._user:
            if i.slug == slug:
                return i
        raise ValueError("Only your own data sources can be changed" if self.instance(slug) else
                         f"There's no data source called '{slug}'")

    def update(self, slug: str, name: str, params: dict[str, Any], secrets: dict[str, str] | None = None) -> SourceInstance:
        """`secrets`: fields to change ("" clears one); fields not listed keep their stored value."""
        inst = self._user_inst(slug)
        t = self.types[inst.type]
        stored = self.secrets.get_all(slug, t.secret_fields())
        merged = {**stored, **{k: v for k, v in (secrets or {}).items()}}
        clean = self._clean(inst.type, {**params, **merged})
        new = inst.model_copy(update={"name": name.strip() or inst.name, "params": clean})
        for k, v in (secrets or {}).items():
            if k in t.secret_fields():
                self.secrets.set(slug, k, v)
        self._user[self._user.index(inst)] = new
        self.reopen(slug)
        self._save()
        return new

    def delete(self, slug: str) -> None:
        inst = self._user_inst(slug)
        t = self.types.get(inst.type)
        for k in (t.secret_fields() if t else []):
            self.secrets.delete(slug, k)
        self._user.remove(inst)
        self.reopen(slug)
        if self.default == slug:
            self.default = "synthetic"
        self._save()

    def duplicate(self, slug: str) -> SourceInstance:
        inst = self.instance(slug)
        if inst is None or inst.slug == "synthetic":
            raise ValueError("This data source can't be duplicated")
        t = self.types.get(inst.type)
        secrets = self.secrets.get_all(slug, t.secret_fields()) if t else {}
        return self.add(f"{inst.name} (copy)", inst.type, dict(inst.params), secrets)

    def set_default(self, slug: str) -> None:
        if self.instance(slug) is None:
            raise ValueError(f"There's no data source called '{slug}'")
        if slug != self.default:
            self.default = slug
            self._save()

    # ---------------------------------------------------------------- sessions

    def snapshot(self, slug: str) -> dict[str, Any]:
        inst = self.instance(slug)
        if inst is None:
            raise ValueError(f"There's no data source called '{slug}'")
        return {"slug": inst.slug, "type": inst.type, "params": dict(inst.params), "name": inst.name}


class _Fixed:
    """A BarSource given directly (SourceRegistry.single)."""

    def __init__(self, source: BarSource):
        self._s = source
        self.native_source = SyntheticNative(source) if not hasattr(source, "inventory") else source

    def bars(self, *a, **k):
        return self._s.bars(*a, **k)
