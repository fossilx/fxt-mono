"""Panel rows: the unit a strategy describes on every page (spec 20). No Qt."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from .model import Side

ROW_ID_PATTERN = r"^[a-z][a-z0-9_-]*$"
RowId = Annotated[str, StringConstraints(pattern=ROW_ID_PATTERN)]


class PanelSpec(BaseModel):
    type: str                    # panel type registry key, e.g. "chart"
    state: dict[str, Any]        # initial state for that panel type


INPUT_KEY_PATTERN = r"^[a-z][a-z0-9_-]{0,39}$"


class CallOption(BaseModel):
    value: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    label: str
    tone: Literal["positive", "neutral", "negative"] = "neutral"


class RowCall(BaseModel):
    """A per-period choice shown in a row's header (spec 21), e.g. strong / neutral / weak.
    Saved as the period input `key`; analysis phase only (locked at Reveal)."""

    key: str = Field(pattern=INPUT_KEY_PATTERN)
    options: list[CallOption] = Field(min_length=2, max_length=5)
    title: str = ""


class PanelRow(BaseModel):
    id: RowId                                # required: the panel's identity everywhere
    title: str
    analysis: PanelSpec
    reveal: PanelSpec | None = None          # None = no reveal panel for this row
    default_height: int | None = None        # None = the panel type's default (see core.panels)
    analysis_prompt: str | None = None
    reveal_prompt: str | None = None
    call: RowCall | None = None              # a per-period choice in the header (spec 21)

    def spec(self, side: Side) -> PanelSpec | None:
        return self.analysis if side is Side.ANALYSIS else self.reveal
