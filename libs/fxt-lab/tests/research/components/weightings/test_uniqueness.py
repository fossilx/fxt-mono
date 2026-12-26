from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.research.components.labelers import TripleBarrierLabeler
from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.components.weightings import UniquenessWeights, business_coord, uniqueness
from fxtlab.research.core import Kind, SymbolKey, build, read_artifact, read_meta

EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")
H = timedelta(hours=1)


def utc(*a):
    return datetime(*a, tzinfo=UTC)


# --- business clock ---------------------------------------------------------------------------


def test_business_coord():
    # bars Fri 20:00, 21:00, then Mon 00:00 (a weekend in between)
    opens = pl.Series([utc(2020, 1, 3, 20), utc(2020, 1, 3, 21), utc(2020, 1, 6, 0)])
    times = pl.Series([utc(2020, 1, 3, 20), utc(2020, 1, 3, 20, 30), utc(2020, 1, 3, 22),
                       utc(2020, 1, 4, 12), utc(2020, 1, 6, 0, 15), utc(2020, 1, 3, 19), utc(2020, 1, 7), None],
                      dtype=pl.Datetime("us", "UTC"))
    pos = business_coord(times, opens, H)
    assert pos[:7].tolist() == [0.0, 0.5, 2.0, 2.0, 2.25, 0.0, 3.0]  # the weekend counts as nothing
    assert np.isnan(pos[7])


# --- the sweep line ---------------------------------------------------------------------------


def _brute(start, end):
    points = sorted(set(start) | set(end))
    u, mc = [], []
    for s, e in zip(start, end, strict=True):
        acc_u = acc_c = 0.0
        for a, b in zip(points, points[1:], strict=False):
            if a >= s and b <= e:
                c = sum(1 for s2, e2 in zip(start, end, strict=True) if s2 <= a and e2 >= b)
                acc_u += (b - a) / c
                acc_c += (b - a) * c
        u.append(acc_u / (e - s))
        mc.append(acc_c / (e - s))
    return np.array(u), np.array(mc)


def test_uniqueness_matches_brute_force():
    rng = random.Random(3)
    start = np.array([rng.uniform(0, 100) for _ in range(60)])
    end = start + np.array([rng.uniform(0.5, 30) for _ in range(60)])
    start[5], end[5] = start[4], end[4]                       # identical lives share exactly
    u, mc = uniqueness(start, end)
    bu, bmc = _brute(start, end)
    assert np.allclose(u, bu) and np.allclose(mc, bmc)
    assert ((u > 0) & (u <= 1)).all() and (mc >= 1 - 1e-12).all()
    # at every instant the live labels' 1/c shares sum to 1: Σ u·life = time covered by any life
    order = np.argsort(start)
    covered, cur_s, cur_e = 0.0, start[order[0]], end[order[0]]
    for i in order[1:]:
        if start[i] > cur_e:
            covered += cur_e - cur_s
            cur_s, cur_e = start[i], end[i]
        else:
            cur_e = max(cur_e, end[i])
    covered += cur_e - cur_s
    assert np.isclose((u * (end - start)).sum(), covered)


def test_disjoint_lives_are_fully_unique():
    u, mc = uniqueness(np.array([0.0, 2.0, 5.0]), np.array([1.0, 4.0, 6.0]))
    assert u.tolist() == [1.0, 1.0, 1.0] and mc.tolist() == [1.0, 1.0, 1.0]


# --- in a chain -------------------------------------------------------------------------------


@pytest.fixture
def chain(research, lake_source, bar_writer, minute_hourly):
    minute, hourly = minute_hourly
    bar_writer("EURJPY", hourly, interval="1HOUR")
    bar_writer("EURJPY", minute, interval="1MIN")
    ev = build(CusumSampler(), EURJPY, research=research, source=lake_source)

    def labels(**kw):
        return build(TripleBarrierLabeler(**kw), EURJPY, research=research, source=lake_source,
                     upstream={"events": ev.artifact_key})

    def weights(lab, **kw):
        res = build(UniquenessWeights(**kw), EURJPY, research=research, source=lake_source,
                    upstream={"labels": lab.artifact_key})
        return res, read_artifact(research, Kind.WEIGHTING, res.artifact_key, EURJPY)[0]

    return labels, weights


def test_weights_table(research, chain):
    labels, weights = chain
    lab = labels()
    res, w = weights(lab)
    lab_df, _ = read_artifact(research, Kind.LABELER, lab.artifact_key, EURJPY)
    assert w.columns[:8] == ["event_id", "symbol", "t0", "life_start", "life_end", "uniqueness", "weight",
                             "weight_uniq"]
    assert w.height == lab_df.height
    assert [p.name for p in res.paths] == ["EURJPY.parquet"]            # one file, all years
    assert read_meta(research, res.paths[0]).year is None

    joined = w.join(lab_df.select("event_id", "status", "ret"), on="event_id")
    bad = joined.filter(pl.col("status") != "ok")
    assert bad.height > 0 and bad["weight"].null_count() == bad.height
    good = joined.filter(pl.col("status") == "ok")
    assert good["weight"].null_count() == 0
    assert good["weight"].mean() == pytest.approx(1.0) and good["weight_uniq"].mean() == pytest.approx(1.0)
    assert good["uniqueness"].max() <= 1.0 and good["uniqueness"].min() > 0
    assert (good["mean_concurrency"] >= 1 - 1e-12).all()
    assert good["uniqueness"].mean() < 0.9                             # lives do overlap here
    # weight ∝ uniqueness · |ret|
    ratio = (good["weight"] / (good["uniqueness"] * good["ret"].abs())).drop_nans()
    assert ratio.max() == pytest.approx(ratio.min())


def test_follow_and_fade_share_uniqueness(chain):
    labels, weights = chain
    _, wf = weights(labels())
    _, wd = weights(labels(side_rule="fade"))
    assert wf["uniqueness"].equals(wd["uniqueness"]) and wf["weight"].equals(wd["weight"])


def test_without_return_attribution(chain):
    labels, weights = chain
    _, w = weights(labels(), return_attribution=False)
    assert w["weight"].equals(w["weight_uniq"], check_names=False)
