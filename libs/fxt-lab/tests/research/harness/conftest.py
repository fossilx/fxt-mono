from __future__ import annotations

import pytest

from fxtlab.research.components.features import BaselineFeatures
from fxtlab.research.components.labelers import TripleBarrierLabeler
from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.components.weightings import UniquenessWeights
from fxtlab.research.core import preview
from fxtlab.research.harness import make_dataset


@pytest.fixture(scope="session")
def chain(hourly_years):
    b = {"1HOUR": hourly_years}
    ev = preview(CusumSampler(), bars=b)
    lab = preview(TripleBarrierLabeler(scan_interval=None), bars=b, upstream={"events": ev})
    w = preview(UniquenessWeights(), bars=b, upstream={"labels": lab})
    f = preview(BaselineFeatures(), bars=b)
    return ev, lab, w, f


@pytest.fixture(scope="session")
def ds(chain, hourly_years):
    _, lab, w, f = chain
    return make_dataset(lab, w, [f], quotes=hourly_years)
