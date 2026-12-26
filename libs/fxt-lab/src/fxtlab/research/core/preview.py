#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core.preview`

Run any stage component in memory: no research root, nothing written. For
notebooks, exploration and tests. The output goes through the same contract
and the same `finalize` as a real build, so what you see is what `build` stores.

    ev  = preview(CusumSampler(h=3), bars={"1HOUR": hourly})
    lab = preview(TripleBarrierLabeler(), bars={"1HOUR": hourly, "1MIN": minute},
                  upstream={"events": ev})
    w   = preview(UniquenessWeights(), bars={"1HOUR": hourly}, upstream={"labels": lab})
    lab.frame                                   # the labels table

Or straight from the lake (only the declared columns are loaded):

    src = LakeSource(get_lake())
    ev  = preview(CusumSampler(), source=src, dataset=EURJPY, years=(2023, 2024))

Inputs are matched to `requires()`: a data input by its role (`bars_1HOUR`) or,
for bars of the artifact's own symbol, by interval (`"1HOUR"`); an upstream
input by role (`"events"`), given as a previous `Preview` (which carries its
config, e.g. for `strategy_id`) or a plain DataFrame. Missing data inputs are
loaded from `source` when one is given. Undeclared inputs are an error.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import polars as pl

from .component import BuildContext, ComponentConfig, ComponentError
from .hashing import artifact_key
from .inputs import Bars, Inputs, Loaded, Upstream
from .meta import CheckRecord, SymbolKey

if TYPE_CHECKING:
    from .builder import DataSource

__all__ = ["Preview", "preview"]

PREVIEW_DATASET = SymbolKey(source="preview", market="preview", symbol="PREVIEW")


@dataclass(frozen=True)
class Preview:
    """ A component's output, validated but not stored. """
    config: ComponentConfig
    frame: pl.DataFrame
    dataset: SymbolKey
    checks: tuple[CheckRecord, ...]

    @property
    def typeid(self) -> str:
        return self.config.typeid()

    def __len__(self) -> int:
        return self.frame.height

    def _repr_html_(self) -> str:                       # notebooks show the table
        return f"<p><b>{self.typeid}</b> · {self.frame.height:,} rows</p>" + self.frame._repr_html_()

    def __repr__(self) -> str:
        return f"Preview({self.typeid}, {self.frame.height} rows)\n{self.frame}"


def preview(
    cfg: ComponentConfig,
    *,
    bars: Mapping[str, pl.DataFrame] | None = None,
    upstream: Mapping[str, Preview | pl.DataFrame] | None = None,
    source: DataSource | None = None,
    dataset: SymbolKey | None = None,
    years: Iterable[int] | None = None,
) -> Preview:
    if not cfg.kind.is_stage or cfg.contract is None:
        raise ComponentError(f"{cfg.typeid()} is a {cfg.kind.value}; only stage components can be previewed")
    ds = dataset or PREVIEW_DATASET
    given = dict(bars or {})
    ups = dict(upstream or {})
    year_set = set(years) if years is not None else None

    decls = cfg.requires()
    wanted_up = {d.role for d in decls if isinstance(d, Upstream)}
    if extra := set(ups) - wanted_up:
        raise ComponentError(f"{cfg.typeid()}: upstream {sorted(extra)} not declared (declares {sorted(wanted_up)})")
    data_roles = {d.role for d in decls if not isinstance(d, Upstream)}
    data_keys = data_roles | {d.interval for d in decls if isinstance(d, Bars) and d.symbol is None}
    if extra := set(given) - data_keys:
        raise ComponentError(f"{cfg.typeid()}: data {sorted(extra)} not declared (declares {sorted(data_roles)})")

    loaders: dict[str, Any] = {}
    upstream_info: dict[str, dict[str, Any]] = {}
    keys: dict[str, str] = {}
    for d in decls:
        if isinstance(d, Upstream):
            if d.role not in ups:
                raise ComponentError(f"{cfg.typeid()}: pass upstream={{{d.role!r}: ...}}")
            up = ups[d.role]
            frame = up.frame if isinstance(up, Preview) else up
            if isinstance(up, Preview):
                upstream_info[d.role] = {"typeid": up.typeid, "config": up.config.payload(),
                                         "artifact_key": up.config.config_hash()}
            loaders[d.role] = _const(frame)
            keys[d.role] = upstream_info.get(d.role, {}).get("artifact_key", "0" * 12)
            continue
        keys[d.role] = "preview"
        frame = given.get(d.role)
        if frame is None and isinstance(d, Bars) and d.symbol is None:
            frame = given.get(d.interval)
        if frame is None:
            if source is None:
                raise ComponentError(f"{cfg.typeid()}: no data for {d.role!r}; pass bars={{...}} or a source")
            frame = source.load(d, ds).frame
        elif isinstance(d, Bars):
            missing = [c for c in d.columns if c not in frame.columns]
            if missing:
                raise ComponentError(f"{cfg.typeid()}: bars for {d.role!r} lack columns {missing}")
            frame = frame.select(list(dict.fromkeys(("time", *d.columns)))).sort("time")
        if year_set is not None and "time" in frame.columns:
            frame = frame.filter(pl.col("time").dt.year().is_in(sorted(year_set)))
        loaders[d.role] = _const(frame)

    inputs = Inputs(loaders)
    out = cfg.run(inputs)
    cfg.contract.check_output(out)
    chash = cfg.config_hash()
    ctx = BuildContext(source=ds.source, market=ds.market, symbol=ds.symbol, config_hash=chash,
                       artifact_key=artifact_key(chash, keys), upstream=upstream_info)
    out = cfg.finalize(out, ctx)
    out, checks = cfg.contract.validate(out)
    return Preview(cfg, out, ds, checks)


def _const(frame: pl.DataFrame):
    def load() -> Loaded:
        return Loaded(frame, ())
    return load
#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
