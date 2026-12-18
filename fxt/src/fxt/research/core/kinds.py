"""Component kinds (component contract spec §2)."""

from __future__ import annotations

from enum import StrEnum

__all__ = ["HARNESS_KINDS", "Kind", "STAGE_KINDS"]


class Kind(StrEnum):
    SAMPLER = "sampler"
    LABELER = "labeler"
    SIDE_RULE = "side_rule"
    FEATURE_GROUP = "feature_group"
    WEIGHTING = "weighting"
    MODEL = "model"
    SIZER = "sizer"
    CV = "cv"
    TRAIN_WINDOW = "train_window"
    BACKTEST = "backtest"
    EXIT = "exit"

    @property
    def is_stage(self) -> bool:
        """Stage components store tables in ``data/research/`` and have artifact keys."""
        return self in STAGE_KINDS


STAGE_KINDS: frozenset[Kind] = frozenset(
    {Kind.SAMPLER, Kind.LABELER, Kind.FEATURE_GROUP, Kind.WEIGHTING}
)
HARNESS_KINDS: frozenset[Kind] = frozenset(Kind) - STAGE_KINDS
