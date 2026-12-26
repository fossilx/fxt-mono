"""Registered components (component contract spec §3, §8).

```python
@component(kind="sampler", name="cusum", version=1)
class CusumSampler(SamplerConfig):
    '''Two-sided CUSUM on vol-normalized hourly log returns.'''
    h: float = Field(3.0, gt=0, description="threshold in vol units")

    def requires(self):
        return (Bars("1HOUR", ("time", "mid_close")),)

@CusumSampler.implementation
def detect(inputs, cfg): ...
```

- The config holds parameters only. ``Field(description=..., ge=..., le=...)`` feeds validation
  and the catalog (``model_json_schema()``); the class docstring is the description.
- ``(kind, name, version)`` is unique; the type id is ``"sampler/cusum@1"``.
- Hash rules are checked when the class is decorated.
- Base classes per kind (``SamplerConfig`` …) are *not* decorated: they're unregistered and
  can't be hashed. A subclass of a registered component must be decorated itself, so it can
  never hash under its parent's type id.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

import polars as pl
from pydantic import BaseModel, ConfigDict

from .contracts import TableContract
from .hashing import check_hash_rules, config_hash
from .kinds import Kind

if TYPE_CHECKING:
    from .inputs import InputDecl, Inputs

__all__ = [
    "BuildContext",
    "ComponentConfig",
    "ComponentError",
    "ComponentRegistry",
    "component",
    "components",
]

C = TypeVar("C", bound="type[ComponentConfig]")


class ComponentError(TypeError):
    """A component is declared or used wrongly (unregistered, no implementation, duplicate)."""


class BuildContext(BaseModel):
    """What ``finalize`` may use to add builder-owned columns.

    ``upstream`` maps each upstream role to ``{"typeid", "config", "artifact_key"}`` of the
    artifact read for it (e.g. a labeler builds ``strategy_id`` from its sampler's label).
    """

    model_config = ConfigDict(frozen=True)

    source: str
    market: str
    symbol: str
    config_hash: str
    artifact_key: str
    upstream: dict[str, dict[str, Any]] = {}

    def upstream_config(self, role: str) -> ComponentConfig:
        """The upstream component's config, rebuilt from its stored metadata."""
        info = self.upstream[role]
        return components.from_payload(info["typeid"], info["config"])


class ComponentConfig(BaseModel):
    """Base for every component config. Parameters only; frozen; unknown fields rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ClassVar[Kind]
    name: ClassVar[str]
    version: ClassVar[int]
    contract: ClassVar[TableContract | None] = None  # set by each stage kind's base class

    # --- identity ---------------------------------------------------------------------------

    @classmethod
    def typeid(cls) -> str:
        tid = cls.__dict__.get("_typeid")
        if tid is None:
            raise ComponentError(f"{cls.__name__} isn't registered; decorate it with @component")
        return tid

    def payload(self) -> dict[str, Any]:
        """The hashed parameters. ``Field(exclude=True)`` fields are left out."""
        return self.model_dump(mode="json")

    def config_hash(self) -> str:
        return config_hash(self.typeid(), self.payload())

    # --- behaviour --------------------------------------------------------------------------

    def requires(self) -> tuple[InputDecl, ...]:
        """Declared inputs. Override; may depend on parameters."""
        return ()

    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        """Add builder-owned columns (e.g. ``event_id``, ``symbol``). Kind base classes override."""
        return df

    @classmethod
    def implementation(cls, fn: Callable[[Inputs, Any], pl.DataFrame]) -> Callable:
        """Decorator attaching the component's one pure function ``(inputs, cfg) -> frame``."""
        if "_typeid" not in cls.__dict__:
            raise ComponentError(f"register {cls.__name__} with @component before its implementation")
        if cls.__dict__.get("_implementation") is not None:
            raise ComponentError(f"{cls.typeid()} already has an implementation")
        cls._implementation = staticmethod(fn)  # type: ignore[attr-defined]
        return fn

    @classmethod
    def has_implementation(cls) -> bool:
        return cls.__dict__.get("_implementation") is not None

    def call(self, *args: Any) -> Any:
        """ Call the implementation as `impl(*args, cfg)`. Harness kinds (cv, model, sizer,
            backtest) use this: their implementations take the kind's own arguments. """
        impl = type(self).__dict__.get("_implementation")
        if impl is None:
            raise ComponentError(f"{self.typeid()} has no implementation")
        fn = impl.__func__ if isinstance(impl, staticmethod) else impl
        return fn(*args, self)

    def run(self, inputs: Inputs) -> pl.DataFrame:
        impl = type(self).__dict__.get("_implementation")
        if impl is None:
            raise ComponentError(f"{self.typeid()} has no implementation")
        out = impl.__func__(inputs, self) if isinstance(impl, staticmethod) else impl(inputs, self)
        if not isinstance(out, pl.DataFrame):
            raise ComponentError(f"{self.typeid()} returned {type(out).__name__}, not a polars DataFrame")
        return out


# --- registry -------------------------------------------------------------------------------


class ComponentRegistry:
    def __init__(self) -> None:
        self._by_typeid: dict[str, type[ComponentConfig]] = {}

    def register(self, cls: type[ComponentConfig], kind: Kind, name: str, version: int) -> None:
        if not (isinstance(cls, type) and issubclass(cls, ComponentConfig)):
            raise ComponentError(f"{cls!r} isn't a ComponentConfig subclass")
        if not name or not name.replace("_", "").isalnum() or not name[0].isalpha():
            raise ComponentError(f"component name {name!r}: letters, digits, '_', starting with a letter")
        if not isinstance(version, int) or version < 1:
            raise ComponentError(f"version must be an int ≥ 1, got {version!r}")
        typeid = f"{kind.value}/{name}@{version}"
        if typeid in self._by_typeid:
            raise ComponentError(f"{typeid} is already registered ({self._by_typeid[typeid].__name__})")
        if kind.is_stage and cls.contract is None:
            raise ComponentError(f"{typeid}: stage components need a table contract (set by the kind's base)")
        check_hash_rules(cls)
        cls.kind = kind
        cls.name = name
        cls.version = version
        cls._typeid = typeid  # type: ignore[attr-defined]
        cls._implementation = None  # type: ignore[attr-defined]
        self._by_typeid[typeid] = cls

    def get(self, kind: Kind | str, name: str, version: int | None = None) -> type[ComponentConfig]:
        kind = Kind(kind)
        if version is not None:
            return self.by_typeid(f"{kind.value}/{name}@{version}")
        matches = [c for c in self._by_typeid.values() if c.kind == kind and c.name == name]
        if not matches:
            raise ComponentError(f"no {kind.value} named {name!r}")
        return max(matches, key=lambda c: c.version)

    def by_typeid(self, typeid: str) -> type[ComponentConfig]:
        try:
            return self._by_typeid[typeid]
        except KeyError:
            raise ComponentError(f"unknown component {typeid}") from None

    def from_payload(self, typeid: str, payload: dict[str, Any]) -> ComponentConfig:
        """Rebuild a config from stored metadata (its hash must come out the same)."""
        cfg = self.by_typeid(typeid).model_validate(payload)
        if cfg.payload() != payload:
            raise ComponentError(f"{typeid}: stored payload doesn't round-trip through the class")
        return cfg

    def list(self, kind: Kind | str | None = None) -> list[type[ComponentConfig]]:
        out = [c for c in self._by_typeid.values() if kind is None or c.kind == Kind(kind)]
        return sorted(out, key=lambda c: (c.kind.value, c.name, c.version))

    def catalog(self, kind: Kind | str | None = None) -> list[dict[str, Any]]:
        """Self-description of every registered component: what a GUI or CLI lists."""
        entries = []
        for cls in self.list(kind):
            try:
                default = cls()
                requires = [_describe_decl(d) for d in default.requires()]
                default_hash: str | None = default.config_hash()
            except Exception:  # required parameters without defaults
                requires, default_hash = None, None
            entries.append({
                "kind": cls.kind.value,
                "name": cls.name,
                "version": cls.version,
                "typeid": cls.typeid(),
                "description": (cls.__doc__ or "").strip(),
                "params": cls.model_json_schema(),
                "requires": requires,
                "default_config_hash": default_hash,
                "contract": cls.contract.describe() if cls.contract else None,
                "implemented": cls.has_implementation(),
                **_kind_extras(cls),
            })
        return entries

    @contextlib.contextmanager
    def scoped(self) -> Iterator[ComponentRegistry]:
        """Registrations made inside the block are removed afterwards (tests)."""
        saved = dict(self._by_typeid)
        try:
            yield self
        finally:
            self._by_typeid = saved

    def __contains__(self, typeid: object) -> bool:
        return typeid in self._by_typeid

    def __len__(self) -> int:
        return len(self._by_typeid)


def _describe_decl(decl: Any) -> dict[str, Any]:
    from dataclasses import asdict

    d = {"type": type(decl).__name__, "role": decl.role}
    d.update({k: (v.value if isinstance(v, Kind) else v) for k, v in asdict(decl).items()})
    return d


def _kind_extras(cls: type[ComponentConfig]) -> dict[str, Any]:
    """Kind bases can expose catalog extras via ``catalog_extras()`` (e.g. target kinds)."""
    fn = getattr(cls, "catalog_extras", None)
    return dict(fn()) if callable(fn) else {}


components = ComponentRegistry()


def component(kind: Kind | str, name: str, version: int) -> Callable[[C], C]:
    """Register a config class as a component."""

    def deco(cls: C) -> C:
        components.register(cls, Kind(kind), name, version)
        return cls

    return deco
