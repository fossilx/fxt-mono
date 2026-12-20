#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p05_wicktator: messages -> calls

Every setup in the channel is a TradingView idea, linked in a message:

    https://uk.tradingview.com/chart/EURNZD/vGvlXonW-VIP-EURNZD-LONG/
                                     symbol  code     title (slug)

The link gives the instrument, the side (title words LONG / BUY, SHORT / SELL)
and a stable id (the 8-character code). Index ideas carry a bias instead:
`JPYWCU/...-JPY-Index-Bullish`, `6S1!/...-CHF-Index-Bearish-New-Index`.

    setups = pair_setups(msgs)      # symbol, side, time, code, title, message_id, posts
    calls  = index_calls(msgs)      # currency, bias (+1 / -1 / 0), symbol, time, code, title, message_id, posts

One row per idea code, at the time of the message that first linked it (ideas
are often reposted: `posts` counts the messages). The time is when members
saw it, which is the earliest anyone could act.

Index symbols: XXXWCU and XXXBASKET (TradingView baskets), CME futures (6A, 6B,
6C, 6E, 6J, 6N, 6S, with a contract suffix like 1!), DXY / DX, and the
xXY family (EXY, BXY, JXY, SXY, CXY, AXY, ZXY). An idea whose symbol is none
of these still counts as an index call when its title says "<CCY>-Index".
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import re

import polars as pl

from fxtlab.apps.research.manual.common.strength import MAJORS

__all__ = ["IDEA_RE", "ideas", "pair_setups", "index_calls", "index_currency", "is_pair", "side_of", "bias_of"]

IDEA_RE = re.compile(r"tradingview\.com/chart/([A-Za-z0-9!._]+)/([A-Za-z0-9]{6,12})-([A-Za-z0-9-]+)")

FUTURES: dict[str, str] = {"6A": "AUD", "6B": "GBP", "6C": "CAD", "6E": "EUR", "6J": "JPY", "6N": "NZD",
                           "6S": "CHF", "DX": "USD"}
XY: dict[str, str] = {"DXY": "USD", "EXY": "EUR", "BXY": "GBP", "JXY": "JPY", "SXY": "CHF", "CXY": "CAD",
                      "AXY": "AUD", "ZXY": "NZD"}

IDEA_SCHEMA: dict[str, pl.DataType] = {
    "message_id": pl.Int64(), "time": pl.Datetime("us", "UTC"), "symbol": pl.String(), "code": pl.String(),
    "title": pl.String(),
}


#!================================================================================(80)
#! reading one idea
#!--------------------------------------------------------------------------------(80)
def _words(title: str) -> set[str]:
    return {w for w in title.upper().split("-") if w}


def is_pair(symbol: str) -> bool:
    s = symbol.upper()
    return len(s) == 6 and s[:3] in MAJORS and s[3:] in MAJORS and s[:3] != s[3:]


def side_of(title: str) -> int:
    """ +1 for LONG / BUY, -1 for SHORT / SELL, 0 if neither or both. """
    w = _words(title)
    up, down = bool(w & {"LONG", "BUY", "LONGS"}), bool(w & {"SHORT", "SELL", "SHORTS"})
    return 1 if up and not down else -1 if down and not up else 0


def bias_of(title: str) -> int | None:
    """ +1 bullish, -1 bearish, 0 neutral, None if the title states none (or both). """
    w = " ".join(_words(title))
    bull, bear = "BULL" in w, "BEAR" in w
    if bull and not bear:
        return 1
    if bear and not bull:
        return -1
    if "NEUTRAL" in w and not (bull or bear):
        return 0
    return None


def index_currency(symbol: str, title: str = "") -> str | None:
    """ The currency an index idea is about, or None if it isn't an index idea. """
    s = symbol.upper().replace("!", "")
    if s.endswith(("WCU", "BASKET")) and s[:3] in MAJORS:
        return s[:3]
    if s in XY:
        return XY[s]
    m = re.fullmatch(r"(6[A-Z]|DX)[A-Z]?\d*", s)
    if m and m.group(1) in FUTURES:
        return FUTURES[m.group(1)]
    m = re.search(r"(?:^|-)(" + "|".join(MAJORS) + r")-INDEX(?:-|$)", title.upper())
    return m.group(1) if m and not is_pair(s) else None


#!================================================================================(80)
#! tables
#!--------------------------------------------------------------------------------(80)
def ideas(msgs: pl.DataFrame) -> pl.DataFrame:
    """ Every TradingView idea link: one row per (message, link). """
    rows = [{"message_id": mid, "time": t, "symbol": m.group(1).upper(), "code": m.group(2), "title": m.group(3)}
            for mid, t, text in msgs.select("id", "time", "text").iter_rows()
            for m in IDEA_RE.finditer(text or "")]
    return pl.DataFrame(rows, schema=IDEA_SCHEMA)


def _first(df: pl.DataFrame) -> pl.DataFrame:
    """ One row per code: the first message, plus how many messages linked it. """
    posts = df.group_by("code").agg(pl.col("message_id").n_unique().alias("posts"))
    return df.sort("time", "message_id").unique("code", keep="first").join(posts, on="code").sort("time", "code")


def pair_setups(msgs: pl.DataFrame) -> pl.DataFrame:
    """ Pair ideas with a side: symbol, side (+1 / -1), time, code, title, message_id, posts. """
    df = ideas(msgs).filter(pl.col("symbol").map_elements(is_pair, return_dtype=pl.Boolean))
    df = df.with_columns(pl.col("title").map_elements(side_of, return_dtype=pl.Int8).alias("side"))
    df = _first(df.filter(pl.col("side") != 0))
    return df.select("symbol", "side", "time", "code", "title", "message_id", "posts")


def index_calls(msgs: pl.DataFrame) -> pl.DataFrame:
    """ Index ideas with a stated bias: currency, bias (+1 / -1 / 0 neutral), symbol, time, code, title, ... """
    df = ideas(msgs)
    if df.height == 0:
        return df.with_columns(pl.lit(None, pl.String).alias("currency"), pl.lit(None, pl.Int8).alias("bias"),
                               pl.lit(0, pl.UInt32).alias("posts"))
    df = df.with_columns(
        pl.struct("symbol", "title").map_elements(lambda r: index_currency(r["symbol"], r["title"]),
                                                  return_dtype=pl.String).alias("currency"),
        pl.col("title").map_elements(bias_of, return_dtype=pl.Int8).alias("bias"),
    ).filter(pl.col("currency").is_not_null() & pl.col("bias").is_not_null())
    df = _first(df)
    return df.select("currency", "bias", "symbol", "time", "code", "title", "message_id", "posts")
