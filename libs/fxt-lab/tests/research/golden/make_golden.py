""" Regenerates the v1 parity goldens. Kept for the record: it needs `fxtlab.research_v1`,
    which was removed after the goldens were made (2026-11-28). The inputs are the
    deterministic synthetic fixtures in tests/fxt/research/conftest.py. """
from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from conftest import make_hourly_bars, make_minute_and_hourly  # noqa: E402
from fxtlab.research_v1.labelers import TripleBarrierLabeler  # noqa: E402
from fxtlab.research_v1.samplers import CUSUMSampler  # noqa: E402

CUSUM = {"default": {}, "h2": {"h": 2.0}, "h4_span12_warm6": {"h": 4.0, "vol_span": 12, "vol_warmup": 6}}
LABELS = {
    "default": ({}, {}),
    "fade": ({}, {"side_rule": "fade"}),
    "k05_n24": ({"k": 0.5, "vertical_bars": 24}, {}),
    "klower2": ({"k_lower": 2.0}, {}),
    "timeout_win": ({}, {"timeout_win": True}),
    "hourly_scan": ({}, {"fine": False}),
}

if __name__ == "__main__":
    hourly = make_hourly_bars(datetime(2019, 11, 18, tzinfo=UTC), 1500)
    for name, params in CUSUM.items():
        CUSUMSampler(**params).sample(hourly).frame.drop("event_id").write_parquet(HERE / f"cusum_{name}.parquet")
    minute, h1 = make_minute_and_hourly(datetime(2019, 11, 25, tzinfo=UTC), 1000)
    events = CUSUMSampler().sample(h1)
    for name, (params, opts) in LABELS.items():
        lab = TripleBarrierLabeler(**params).label(events, h1, fine_bars=minute if opts.get("fine", True) else None)
        f = lab.with_side(opts.get("side_rule", "follow"), timeout_positive_is_win=opts.get("timeout_win", False))
        f.frame.drop("event_id").rename({"ret": "touch_ret"}).write_parquet(HERE / f"tb_{name}.parquet")
    print(sorted(p.name for p in HERE.glob("*.parquet")))
