from __future__ import annotations

import pytest
from toys import EVENTS, ToyHorizon, ToyJump, ToySamplerBase

from fxtlab.research.core import ComponentConfig, ComponentError, Kind, component, components


def test_type_id_and_lookup():
    assert ToyJump.typeid() == "sampler/toy_jump@1"
    assert components.get("sampler", "toy_jump") is ToyJump
    assert components.get(Kind.SAMPLER, "toy_jump", version=1) is ToyJump
    assert components.by_typeid("labeler/toy_horizon@1") is ToyHorizon


def test_latest_version_wins_and_old_versions_stay():
    with components.scoped():
        @component("sampler", "toy_jump", 2)
        class ToyJump2(ToySamplerBase):
            h: float = 1.0

        assert components.get("sampler", "toy_jump") is ToyJump2
        assert components.get("sampler", "toy_jump", 1) is ToyJump
        assert ToyJump2().config_hash() != ToyJump().config_hash()  # same params, new version
    assert components.get("sampler", "toy_jump") is ToyJump  # scoped registration removed


def test_duplicate_type_id_rejected():
    with components.scoped(), pytest.raises(ComponentError, match="already registered"):
        @component("sampler", "toy_jump", 1)
        class Dup(ToySamplerBase):
            pass


def test_stage_components_need_a_contract():
    with components.scoped(), pytest.raises(ComponentError, match="contract"):
        @component("sampler", "no_contract", 1)
        class NoContract(ComponentConfig):
            pass


def test_harness_components_need_no_contract():
    with components.scoped():
        @component("sizer", "toy_all", 1)
        class ToyAll(ComponentConfig):
            cap: float = 1.0

        assert ToyAll().config_hash()


def test_unregistered_classes_cant_hash():
    with pytest.raises(ComponentError, match="isn't registered"):
        ToySamplerBase().config_hash()

    class Sub(ToyJump):  # a subclass must be registered itself
        pass

    with pytest.raises(ComponentError, match="isn't registered"):
        Sub().config_hash()


def test_one_implementation_per_component():
    with pytest.raises(ComponentError, match="already has an implementation"):
        ToyJump.implementation(lambda inputs, cfg: None)


def test_names_and_versions_validated():
    with components.scoped():
        with pytest.raises(ComponentError):
            component("sampler", "bad-name", 1)(type("X", (ToySamplerBase,), {}))
        with pytest.raises(ComponentError):
            component("sampler", "ok", 0)(type("Y", (ToySamplerBase,), {}))


def test_payload_round_trip():
    cfg = ToyJump(h=2.5)
    again = components.from_payload(cfg.typeid(), cfg.payload())
    assert again == cfg and again.config_hash() == cfg.config_hash()


def test_catalog_describes_components():
    entry = next(e for e in components.catalog("sampler") if e["typeid"] == "sampler/toy_jump@1")
    assert entry["description"].startswith("Fires when")
    assert entry["params"]["properties"]["h"]["default"] == 1.0
    assert entry["requires"][0]["role"] == "bars_1HOUR"
    assert entry["contract"]["name"] == "events"
    assert entry["default_config_hash"] == ToyJump().config_hash()
    assert entry["implemented"] is True

    lab = next(e for e in components.catalog("labeler") if e["name"] == "toy_horizon")
    assert lab["requires"][0] == {"type": "Upstream", "role": "events", "name": "events", "kind": "sampler"}


def test_contract_on_class():
    assert ToyJump.contract is EVENTS
