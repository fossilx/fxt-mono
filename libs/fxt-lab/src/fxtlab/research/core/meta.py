#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core.meta`

Metadata stored with every research file (component contract spec §4, §4.3, §6).

`ArtifactMeta@1` is a VersionedModel in its own registry (`RESEARCH_MODELS`), so it
travels in the parquet footer the same way BarsMeta does (ParquetStore namespace,
`type` + `json` envelope keys).

The meta is self-checking: `config_hash` must match `typeid` + `config`, and
`artifact_key` must match `config_hash` + `input_keys`. Both are re-checked
whenever a meta is built or read back, so a file can't claim an identity its
contents don't have.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from fxtlake.core.versioned import VersionedModel, VersionedModelRegistry
from fxtlake.models import CheckRecord

from .hashing import artifact_key, config_hash, is_hash
from .kinds import Kind

__all__ = [
    "RESEARCH_MODELS",
    "ArtifactMeta",
    "CheckRecord",
    "FileRef",
    "MetaIntegrityError",
    "SymbolKey",
]

RESEARCH_MODELS: VersionedModelRegistry[int] = VersionedModelRegistry(default_version=1)


class MetaIntegrityError(ValueError):
    """ A stored meta's hashes don't match its own contents. """


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FileRef(_Frozen):
    """ One input file read while building an artifact. """
    root: Literal["lake", "research", "external"]
    path: str                     # posix, relative to its root
    sha256: str
    typeid: str | None = None     # the file's own stored type id, if it has one


class SymbolKey(_Frozen):
    """ Which market data an artifact was built for. Partitions below the artifact
        key. No interval: one artifact can draw on several bar intervals. """
    source: str
    market: str
    symbol: str

    def __str__(self) -> str:
        return f"{self.source}/{self.market}/{self.symbol}"


@RESEARCH_MODELS.register("ArtifactMeta", 1)
class ArtifactMeta(VersionedModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Kind
    typeid: str                              # "sampler/cusum@1"
    config: dict[str, Any]                   # the hashed payload
    config_hash: str
    artifact_key: str
    input_keys: dict[str, str]               # {role: upstream artifact key or data id}
    dataset: SymbolKey
    year: int | None                         # set exactly when the contract partitions by year
    rows: int = Field(ge=0)
    first_time: datetime | None = None       # coverage of this file (§4.3)
    last_time: datetime | None = None
    inputs: tuple[FileRef, ...] = ()
    checks: tuple[CheckRecord, ...] = ()
    code_version: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _integrity(self) -> ArtifactMeta:
        if not (is_hash(self.config_hash) and is_hash(self.artifact_key)):
            raise MetaIntegrityError("config_hash and artifact_key must be 12 lowercase hex chars")
        expected = config_hash(self.typeid, self.config)
        if expected != self.config_hash:
            raise MetaIntegrityError(
                f"config_hash {self.config_hash} doesn't match typeid + config ({expected})")
        expected = artifact_key(self.config_hash, self.input_keys)
        if expected != self.artifact_key:
            raise MetaIntegrityError(
                f"artifact_key {self.artifact_key} doesn't match config + inputs ({expected})")
        if not self.typeid.startswith(f"{self.kind.value}/"):
            raise MetaIntegrityError(f"typeid {self.typeid} isn't a {self.kind.value}")
        return self

    @property
    def passed(self) -> bool:
        return all(c.ok for c in self.checks)

    @property
    def failed_checks(self) -> tuple[CheckRecord, ...]:
        return tuple(c for c in self.checks if not c.ok)

    def same_identity(self, other: ArtifactMeta) -> bool:
        """ Same artifact: kind, type id, config, input keys and key all agree. """
        return (self.kind, self.typeid, self.config, self.input_keys, self.artifact_key) == (
            other.kind, other.typeid, other.config, other.input_keys, other.artifact_key)

    @classmethod
    def from_json(cls, raw: str | bytes) -> ArtifactMeta:
        """ Parse, surfacing `MetaIntegrityError` instead of pydantic's wrapper. """
        try:
            return cls.model_validate_json(raw)
        except ValidationError as exc:
            for err in exc.errors():
                inner = (err.get("ctx") or {}).get("error")
                if isinstance(inner, MetaIntegrityError):
                    raise inner from None
            raise


