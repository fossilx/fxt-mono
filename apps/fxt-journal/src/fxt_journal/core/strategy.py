"""Strategy contract, registry and session-creation validation."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel

from .model import OrderMode, Period, Side

from .rows import ROW_ID_PATTERN, CallOption, PanelRow, PanelSpec, RowCall, RowId  # noqa: F401  (re-exported)
from .pages import PeriodPages, single_page, validate_pages

if TYPE_CHECKING:
    from .data import DataView
    from .panels import TableData


class PageContext(BaseModel):
    """What a strategy may use besides params and the period when building pages or tables (spec 21)."""

    model_config = {"arbitrary_types_allowed": True}

    settings: Any = None                 # the strategy's effective settings for the session (or None)
    inputs: dict[str, str] = {}          # this period's row calls (analysis phase, before the cutoff)


def _takes_ctx(fn) -> bool:
    import inspect
    try:
        return "ctx" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def build_pages(strategy: "Strategy", params: BaseModel, period: Period,
                ctx: PageContext | None = None) -> PeriodPages:
    """Call `strategy.pages`, passing the context only to strategies that declare `ctx`."""
    if _takes_ctx(strategy.pages):
        return strategy.pages(params, period, ctx=ctx or PageContext())
    return strategy.pages(params, period)


def run_compute(strategy: "Strategy", source: str, params: BaseModel, period: Period, view: "DataView",
                args: dict[str, Any], ctx: PageContext | None = None) -> "TableData":
    if _takes_ctx(strategy.compute):
        return strategy.compute(source, params, period, view, args, ctx=ctx or PageContext())
    return strategy.compute(source, params, period, view, args)


class Strategy(ABC):
    id: ClassVar[str]
    version: ClassVar[int]
    name: ClassVar[str]
    description: ClassVar[str] = ""
    aliases: ClassVar[tuple[str, ...]] = ()     # former ids, so older session files still open
    panel_types: ClassVar[tuple[str, ...]] = ()  # panel types used; checked when the plugin loads (spec 60)
    Params: ClassVar[type[BaseModel]]
    # Display/process preferences that can change any time (spec 60, "Settings"); unlike params they
    # don't define the periods. Shown in the settings dialog; user scope plus per-session overrides.
    Settings: ClassVar[type[BaseModel] | None] = None

    def prepare_params(self, params: BaseModel) -> BaseModel:
        """Called once when a session is created, before periods are generated; the result is what
        gets saved. Use it to fill in values chosen at creation time (e.g. a random data seed)."""
        return params

    @abstractmethod
    def periods(self, params: BaseModel) -> list[Period]:
        """All periods, in the strategy's order."""

    def pages(self, params: BaseModel, period: Period) -> PeriodPages:
        """The period's pages (spec 06). Default: one analysis page holding `rows()`."""
        return single_page(self.rows(params, period))

    def rows(self, params: BaseModel, period: Period) -> list[PanelRow]:
        """Simple strategies: the rows of a single analysis page. Row ids keep their meaning."""
        raise NotImplementedError(f"{type(self).__name__} must implement pages() or rows()")

    def compute(self, source: str, params: BaseModel, period: Period, view: DataView,
                args: dict[str, Any]) -> TableData:
        """Data for `table` panels (spec 10). `view` is limited to the panel's side."""
        raise KeyError(f"{type(self).__name__} has no computation '{source}'")

    def setting_bindings(self, row: PanelRow, side: Side) -> dict[str, str]:
        """Panel settings driven by this strategy's Settings: {panel setting: strategy setting key}.

        The panel receives the effective values, and an adjustment made on the panel itself (e.g.
        Ctrl+wheel on a chart's price axis) is saved as a session override of that strategy setting.
        """
        return {}

    def summary(self, params: BaseModel) -> str:
        """Short text for session lists, e.g. 'EURUSD 4H'."""
        return ""


# --------------------------------------------------------------------------- registry

_REGISTRY: dict[str, type[Strategy]] = {}


def register(cls: type[Strategy]) -> type[Strategy]:
    _REGISTRY[cls.id] = cls
    for alias in cls.aliases:
        _REGISTRY.setdefault(alias, cls)
    return cls


def load_strategies() -> dict[str, type[Strategy]]:
    """Every registered strategy: those from plugins (loaded once, spec 60) plus any registered
    directly with `register` (tests)."""
    from ..plugins import load_plugins
    load_plugins()
    return dict(_REGISTRY)


# --------------------------------------------------------------------------- validation

class ValidationIssue(BaseModel):
    period_id: str | None = None
    row_id: str | None = None           # or a page id, for page-level issues
    message: str

    def __str__(self) -> str:
        where = " / ".join(x for x in (self.period_id, self.row_id) if x)
        return f"[{where}] {self.message}" if where else self.message


class StrategyValidationError(ValueError):
    def __init__(self, issues: list[ValidationIssue]):
        self.issues = issues
        super().__init__("\n".join(str(i) for i in issues))


def validate_session(
    periods: list[Period],
    pages_by_period: dict[str, PeriodPages],
    order_mode: OrderMode,
) -> list[ValidationIssue]:
    """All checks from spec 20 'Validation at session creation'. Empty list = valid."""
    issues: list[ValidationIssue] = []
    if not periods:
        return [ValidationIssue(message="strategy produced no periods")]

    seen: set[str] = set()
    for p in periods:
        if not p.id:
            issues.append(ValidationIssue(message="period with empty id"))
        elif p.id in seen:
            issues.append(ValidationIssue(period_id=p.id, message="duplicate period id"))
        seen.add(p.id)

    if order_mode is OrderMode.IN_ORDER:
        for prev, nxt in zip(periods, periods[1:]):
            if nxt.cutoff < prev.cutoff:
                issues.append(ValidationIssue(
                    period_id=nxt.id, message=f"cutoff earlier than previous period {prev.id}"))
            if prev.reveal.end > nxt.cutoff:
                issues.append(ValidationIssue(
                    period_id=prev.id,
                    message=f"reveal window ends after the next period's cutoff ({nxt.id}); "
                            "it would show data the next analysis must not see"))

    pattern = re.compile(ROW_ID_PATTERN)
    types_by_row: dict[tuple[str, str], str] = {}
    for p in periods:
        pages = pages_by_period.get(p.id)
        if pages is None:
            issues.append(ValidationIssue(period_id=p.id, message="strategy produced no pages"))
            continue
        for where, message in validate_pages(pages):
            issues.append(ValidationIssue(period_id=p.id, row_id=where, message=message))
        for row in pages.all_rows():
            if not pattern.match(row.id):
                issues.append(ValidationIssue(period_id=p.id, row_id=row.id, message="invalid row id"))
            for side in Side:
                spec = row.spec(side)
                if spec is None:
                    continue
                key = (row.id, side.value)
                known = types_by_row.setdefault(key, spec.type)
                if known != spec.type:
                    issues.append(ValidationIssue(
                        period_id=p.id, row_id=row.id,
                        message=f"{side.value} panel type '{spec.type}' differs from '{known}' "
                                "used for this row id in another period"))
    return issues
