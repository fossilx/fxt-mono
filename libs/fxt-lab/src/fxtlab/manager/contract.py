#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.contract`: the proposals table

The one interface between a proposal source (a rule strategy, later the v3
pipeline) and the manager. One row per candidate trade.

    column        type                 notes
    proposal_id   str                  stable id: proposal_id(source_hash, symbol, time)
    symbol        str
    side          i8                   +1 long / -1 short
    time          datetime[us, UTC]    decision time (a bar close); the fill is at the next quote
    size          f64                  units of the base position size (1.0 default)
    source_id     str                  e.g. "donchian_20_follow"
    confidence    f64, nullable        calibrated P(success) in [0, 1]
    stop_loss     f64, nullable        price level
    take_profit   f64, nullable        price level
    target_price  f64, nullable        where the source expects price to go

Missing optional values are null, never 0. The entry price is not part of a
proposal: the broker fills at the first quote at or after `time`.

    check_proposals(df)        -> df with the schema's column order and dtypes (raises on problems)
    proposal_id(h, "EURJPY", t) -> "3f9a1c0d2e4b7a61"
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import hashlib
from datetime import datetime

import polars as pl

__all__ = ["PROPOSAL_SCHEMA", "OPTIONAL", "ProposalError", "check_proposals", "proposal_id", "empty_proposals"]

PROPOSAL_SCHEMA: dict[str, pl.DataType] = {
    "proposal_id": pl.String(),
    "symbol": pl.String(),
    "side": pl.Int8(),
    "time": pl.Datetime("us", "UTC"),
    "size": pl.Float64(),
    "source_id": pl.String(),
    "confidence": pl.Float64(),
    "stop_loss": pl.Float64(),
    "take_profit": pl.Float64(),
    "target_price": pl.Float64(),
}

#: columns a source may leave out (they're added as nulls)
OPTIONAL: tuple[str, ...] = ("confidence", "stop_loss", "take_profit", "target_price")


class ProposalError(ValueError):
    """ A proposals table that breaks the contract. """


#!================================================================================(80)
#! helpers
#!--------------------------------------------------------------------------------(80)
def proposal_id(source_hash: str, symbol: str, time: datetime) -> str:
    """ First 16 hex of sha256("<source_hash>|<symbol>|<time iso>"): stable across reruns,
        distinct across source configs. """
    text = f"{source_hash}|{symbol}|{time.isoformat()}"
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:16]


def empty_proposals() -> pl.DataFrame:
    return pl.DataFrame(schema=PROPOSAL_SCHEMA)


def check_proposals(df: pl.DataFrame) -> pl.DataFrame:
    """ Validate a proposals table and return it in schema order and dtypes.

        Optional columns that are missing are added as nulls. Raises ProposalError on:
        missing required columns, nulls in required columns, side not +-1, size <= 0,
        confidence outside [0, 1], non-positive price levels, duplicate proposal ids.
    """
    missing = [c for c in PROPOSAL_SCHEMA if c not in df.columns and c not in OPTIONAL]
    if missing:
        raise ProposalError(f"missing columns: {missing}")
    df = df.with_columns(pl.lit(None, dtype=PROPOSAL_SCHEMA[c]).alias(c) for c in OPTIONAL if c not in df.columns)
    try:
        df = df.select(pl.col(c).cast(t, strict=True) for c, t in PROPOSAL_SCHEMA.items())
    except Exception as e:
        raise ProposalError(f"bad dtypes: {e}") from e

    required = [c for c in PROPOSAL_SCHEMA if c not in OPTIONAL]
    nulls = [c for c in required if df[c].null_count()]
    if nulls:
        raise ProposalError(f"nulls in required columns: {nulls}")
    if df.height == 0:
        return df

    problems: list[str] = []
    if not df["side"].is_in([1, -1]).all():
        problems.append("side must be +1 or -1")
    if (df["size"] <= 0).any():
        problems.append("size must be > 0")
    conf = df["confidence"].drop_nulls()
    if conf.len() and ((conf < 0) | (conf > 1)).any():
        problems.append("confidence must be in [0, 1]")
    for c in ("stop_loss", "take_profit", "target_price"):
        v = df[c].drop_nulls()
        if v.len() and (v <= 0).any():
            problems.append(f"{c} must be > 0")
    if df["proposal_id"].n_unique() != df.height:
        problems.append("proposal_id must be unique")
    if problems:
        raise ProposalError("; ".join(problems))
    return df.sort("symbol", "time", "proposal_id")
