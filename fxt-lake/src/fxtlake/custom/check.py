#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom.check

Is every registered series complete and up to date? Same Finding rows as
fxtlake.lake_check; `pixi run lake-check` reports both. One Finding per
(series, interval, year), since a series' symbols are always built together.

Expected years: the series' first_year .. the current year. Registering a series is
what makes it required, so there's nothing to add to refdata.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime

from fxtlake.derived.jobs import State
from fxtlake.lake_check import Finding, FindingStatus
from fxtlake.paths import Lake

from .base import SeriesDef
from .build import input_files, series_state
from .registry import SERIES

__all__ = ["check_series"]

_STATUS: dict[State, FindingStatus] = {
    State.CURRENT: "ok", State.MISSING: "missing", State.STALE: "stale", State.FAILED: "failed",
}


#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
def check_series(
    lake: Lake,
    *,
    series: Iterable[SeriesDef] | None = None,
    source: str = "dukascopy",
    names: set[str] | None = None,
    years: set[int] | None = None,
    today: date | None = None,
    verify_inputs: bool = True,
    on_progress: Callable[[str], None] = lambda _m: None,
) -> list[Finding]:
    """ `names` filters by series name (any case); a set without series names gives no findings. """
    today = today or datetime.now(UTC).date()
    keep = None if names is None else {n.lower() for n in names}
    out: list[Finding] = []
    for defn in SERIES.values() if series is None else series:
        if keep is not None and defn.name not in keep:
            continue
        on_progress(defn.name)
        for interval in defn.intervals:
            for y in range(defn.first_year, today.year + 1):
                if years is not None and y not in years:
                    continue
                gone = [s for s, p in input_files(lake, defn, source, interval, y).items() if not p.exists()]
                if gone:
                    status: FindingStatus = "blocked"
                    reason = f"{len(gone)} input(s) missing: {', '.join(gone[:3])}" + (", ..." if gone[3:] else "")
                else:
                    state, reason = series_state(lake, defn, source, interval, y, verify_inputs=verify_inputs)
                    status = _STATUS[state]
                fix = {
                    "missing": f"pixi run custom build {defn.name} -y {y}",
                    "stale":   f"pixi run custom build {defn.name} -y {y}",
                    "failed":  f"pixi run custom status {defn.name} -y {y}",
                }.get(status)
                out.append(Finding(source, defn.market, defn.name, "custom", interval, y, status, reason, fix))
    return out
#-
