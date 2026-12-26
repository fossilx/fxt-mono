from __future__ import annotations

import math

import pytest
from pydantic import BaseModel, Field
from toys import EVENTS, ToyJump

from fxtlab.research.core import (
    ComponentConfig,
    HashRuleError,
    artifact_key,
    canonical_json,
    component,
    components,
    config_hash,
    is_hash,
)


class _Base(ComponentConfig):
    contract = EVENTS


def test_canonical_json_is_order_independent():
    expected = '{"a":[1,2],"b":1}'
    assert canonical_json({"b": 1, "a": [1, 2]}) == canonical_json({"a": [1, 2], "b": 1}) == expected


def test_non_finite_rejected():
    with pytest.raises(ValueError):
        canonical_json({"x": math.nan})
    with pytest.raises(ValueError):
        canonical_json({"x": math.inf})


def test_int_and_float_hash_the_same_for_float_fields():
    assert ToyJump(h=1).config_hash() == ToyJump(h=1.0).config_hash()


def test_excluded_fields_dont_change_the_hash():
    assert ToyJump(note="hello").config_hash() == ToyJump().config_hash()
    assert "note" not in ToyJump(note="x").payload()


def test_golden_hashes():
    # Pinned: if these change, every stored artifact would be orphaned. Change only on purpose.
    assert ToyJump().config_hash() == config_hash("sampler/toy_jump@1", {"h": 1.0})
    assert ToyJump().config_hash() == "1f89e597add1"
    assert artifact_key("1f89e597add1", {"bars_1HOUR": "bars/1HOUR@TestBars1"}) == "6ac0196cc3ba"


def test_type_id_is_part_of_the_hash():
    assert config_hash("sampler/a@1", {"h": 1.0}) != config_hash("sampler/a@2", {"h": 1.0})
    assert config_hash("sampler/a@1", {"h": 1.0}) != config_hash("sampler/b@1", {"h": 1.0})


def test_int_float_union_rejected_at_definition():
    with components.scoped(), pytest.raises(HashRuleError, match="int | float"):
        @component("sampler", "bad_union", 1)
        class Bad(_Base):
            k: int | float = 1


def test_sets_rejected_at_definition():
    with components.scoped(), pytest.raises(HashRuleError, match="sets"):
        @component("sampler", "bad_set", 1)
        class Bad(_Base):
            names: frozenset[str] = frozenset()


def test_rules_reach_nested_models_and_containers():
    class Inner(BaseModel):
        k: float | int = 1.0

    with components.scoped(), pytest.raises(HashRuleError, match="Inner.k"):
        @component("sampler", "bad_nested", 1)
        class Bad(_Base):
            inner: tuple[Inner, ...] = ()


def test_artifact_key_needs_a_config_hash():
    with pytest.raises(ValueError):
        artifact_key("nothex", {})
    assert is_hash(artifact_key(ToyJump().config_hash(), {}))


def test_constraints_validate():
    with pytest.raises(ValueError):
        ToyJump(h=0)
    with pytest.raises(ValueError):
        ToyJump(unknown=1)  # extra fields forbidden


def test_field_metadata_reaches_schema():
    schema = ToyJump.model_json_schema()
    assert schema["properties"]["h"]["description"] == "jump size"
    assert schema["properties"]["h"]["exclusiveMinimum"] == 0


_ = Field  # keep import for readers
