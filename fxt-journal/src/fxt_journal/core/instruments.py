"""Instrument facts used by panels. No Qt."""

from __future__ import annotations


def pip_size(symbol: str) -> float:
    """Price change of one pip: 0.01 for JPY-quoted pairs, 0.0001 for other forex pairs.

    Metals and indices aren't supported by the data sources yet; they get 0.0001 until they are.
    """
    sym = symbol.upper().split("#")[0].replace("/", "")
    return 0.01 if sym.endswith("JPY") else 0.0001
