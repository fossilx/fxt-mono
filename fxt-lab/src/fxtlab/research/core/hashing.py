#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core.hashing`

Component identities on top of `fxtlake.core.hashing` (component contract spec §4).

    config_hash("sampler/cusum@1", {"h": 3.0, ...})          -> 12 hex chars
    artifact_key(config_hash, {"bars_1HOUR": "bars/1HOUR@BarsMeta@1"})

- `config_hash`: the component's type id + its own parameters
  (= `fxtlake.core.hashing.content_hash(typeid, payload)`). Stable whatever feeds it.
- `artifact_key`: a config hash + the keys (or data ids) of every input, hashed
  under the fixed type id `ArtifactKey@1`. Identifies one stored output.

Hash rules (checked when a config class is registered, `check_hash_rules`):
- no `int | float` unions (`k=1` and `k=1.0` must hash the same; type the field
  as `float`),
- no `set` / `frozenset` fields (dump order isn't stable; use tuples),
- NaN / inf are rejected by `canonical_json`.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import types
import typing
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from fxtlake.core.hashing import HASH_LEN, HASH_PATTERN, canonical_json, content_hash

__all__ = [
    "ARTIFACT_KEY_TYPE",
    "HASH_LEN",
    "HASH_PATTERN",
    "HashRuleError",
    "artifact_key",
    "canonical_json",
    "check_hash_rules",
    "config_hash",
    "is_hash",
]

#: type id the artifact-key payload is hashed under (bump only on purpose: every key changes)
ARTIFACT_KEY_TYPE = "ArtifactKey@1"


class HashRuleError(TypeError):
    """ A config class breaks a hash rule. Raised when the class is registered. """


#!================================================================================(80)
#! identities
#!--------------------------------------------------------------------------------(80)
def config_hash(typeid: str, payload: Mapping[str, Any]) -> str:
    """ Hash of a component's settings: type id (`kind/name@version`) + parameters. """
    return content_hash(typeid, dict(payload))


def artifact_key(config_hash_: str, inputs: Mapping[str, str]) -> str:
    """ Hash of one stored output: its config hash + `{role: input key or data id}`. """
    if not is_hash(config_hash_):
        raise ValueError(f"not a config hash: {config_hash_!r}")
    return content_hash(ARTIFACT_KEY_TYPE, {"config": config_hash_, "inputs": dict(inputs)})


def is_hash(value: object) -> bool:
    return (isinstance(value, str) and len(value) == HASH_LEN
            and all(c in "0123456789abcdef" for c in value))


#!================================================================================(80)
#! hash rules
#!--------------------------------------------------------------------------------(80)
def check_hash_rules(model: type[BaseModel]) -> None:
    """ Raise `HashRuleError` if a field of `model` (or of nested models) breaks a rule. """
    _check_model(model, seen=set())


def _check_model(model: type[BaseModel], seen: set[type]) -> None:
    if model in seen:
        return
    seen.add(model)
    for name, field in model.model_fields.items():
        _check_type(field.annotation, f"{model.__name__}.{name}", seen)


def _check_type(tp: Any, where: str, seen: set[type]) -> None:
    if tp is None:
        return
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)

    if origin is typing.Annotated:
        _check_type(args[0], where, seen)
        return
    if tp in (set, frozenset) or origin in (set, frozenset):
        raise HashRuleError(f"{where}: sets don't dump in a stable order; use a tuple")
    if origin in (typing.Union, types.UnionType):
        members = {a for a in args if a is not type(None)}
        if int in members and float in members:
            raise HashRuleError(f"{where}: int | float union; type the field as float")
        for a in args:
            _check_type(a, where, seen)
        return
    if origin is typing.Literal:
        return
    for a in args:
        if a is not Ellipsis:
            _check_type(a, where, seen)
    if isinstance(tp, type) and issubclass(tp, BaseModel):
        _check_model(tp, seen)

