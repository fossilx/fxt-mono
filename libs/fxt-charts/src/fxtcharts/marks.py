"""Lines and markers an app puts on the charts. No Qt.

The library only draws them and reports what the user does; what a line means is up to the app.
They come in named groups (for example one per trade) so an app can replace a group in one call.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class Line:
    """A horizontal line at a price."""

    id: str                           # unique within its group
    price: float
    text: str = ""                    # shown on the line, at the right
    color: str = "@accent"            # "#rrggbb", or "@name" for a theme color
    style: Literal["solid", "dashed", "dotted"] = "solid"
    width: int = 1
    draggable: bool = False
    start: int | None = None          # UTC seconds where it begins; None = the left edge
    end: int | None = None            # and where it ends; None = the right edge
    label: bool = True                # without one, `text` isn't shown either


@dataclass(frozen=True, slots=True)
class Marker:
    """A small mark at a time and price."""

    id: str
    time: int                         # UTC seconds; drawn on the bar that contains it
    price: float
    shape: Literal["up", "down", "dot", "cross"] = "dot"
    color: str = "@accent"
    text: str = ""


@dataclass(frozen=True, slots=True)
class MarkGroup:
    name: str
    symbol: str
    lines: tuple[Line, ...] = ()
    markers: tuple[Marker, ...] = ()

    def __post_init__(self) -> None:
        for kind, items in (("line", self.lines), ("marker", self.markers)):
            ids = [i.id for i in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"group '{self.name}': {kind} ids must be unique")

    def payload(self) -> dict[str, Any]:
        return {"group": self.name, "symbol": self.symbol,
                "lines": [asdict(v) | {"start": _ms(v.start), "end": _ms(v.end)} for v in self.lines],
                "markers": [asdict(m) | {"time": _ms(m.time)} for m in self.markers]}


def group(name: str, symbol: str, lines: Sequence[Line] = (), markers: Sequence[Marker] = ()) -> MarkGroup:
    return MarkGroup(name, symbol, tuple(lines), tuple(markers))


def _ms(seconds: int | None) -> int | None:
    return None if seconds is None else int(seconds) * 1000
