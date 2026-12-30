"""A plugin that "downloads" made-up daily prices of two indices, slowly if asked. The tests copy it to a plugins folder."""

import os
import time

import numpy as np

from fxtcharts import Bars
from fxtreplay.plugins import Plugin
from fxtreplay.sources import DownloadSource, QuoteBars, SourceType, SymbolInfo


class Toy(DownloadSource):
    parallel = 2

    def symbols(self):
        return [SymbolInfo("^SPX", "S&P 500 index", resolution=86_400, kind="index", hours="0930-1600"),
                SymbolInfo("^VIX", "Volatility index", resolution=86_400, kind="index")]

    def fetch(self, symbol, start, end):
        time.sleep(float(os.environ.get("TOY_WAIT", 0)))
        while os.path.exists(os.environ.get("TOY_HOLD", "")):    # a slow download, for as long as a test needs
            time.sleep(0.02)
        if os.environ.get("TOY_FAILS"):
            raise ConnectionError("no network")
        with open(os.environ["TOY_LOG"], "a") as f:
            f.write(f"{symbol} {start}\n")
        days = np.arange(start, end, 86_400)
        days = days[(days // 86_400 + 3) % 7 < 5]                # Monday to Friday
        close = 4000 + (days // 86_400) % 97 * 10.0
        bars = Bars(days, close - 5, close + 9, close - 9, close, close * 0 + 1)
        return QuoteBars.around(bars, 0), bars.volume


class ToyType(SourceType):
    id = "toy"
    name = "Toy"

    def open(self, name, params, cache):
        return Toy(name, cache, 86_400)


class ToyPlugin(Plugin):
    id = "toy"
    name = "Toy"

    def source_types(self):
        return [ToyType()]


plugin = ToyPlugin()
