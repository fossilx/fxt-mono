"""
`fxtlake.settings`

Where the lake lives. The only required setting is the data dir, which holds:

    <data>/
    ├── ingest/     downloads, before consolidation
    ╰── lake/       raw/, derived/, custom/

It comes from the `FXTLAKE_DATA` env var, which each pixi project that uses the
lake sets in its `[activation.env]`:

    FXTLAKE_DATA = "$PIXI_PROJECT_ROOT/data"                # in fxt-lake
    FXTLAKE_DATA = "$PIXI_PROJECT_ROOT/../../fxt-lake/data"    # in fxt, fxt-journal

There is deliberately no default: a guessed path would point at an empty dir in
every project but this one, and nothing would tell you.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["PARQUET_NAMESPACE", "LakeSettings", "get_settings"]

#! written into the metadata of every parquet file in the lake: part of the
#! file format, not a setting. Changing it makes existing files unreadable.
PARQUET_NAMESPACE = "fxt-data"

ENV_VAR = "FXTLAKE_DATA"


class LakeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FXTLAKE_", extra="ignore")

    data: Path      # FXTLAKE_DATA, required

    @field_validator("data")
    @classmethod
    def _resolve(cls, p: Path) -> Path:
        p = p.expanduser()
        if not p.is_absolute():
            base = os.environ.get("PIXI_PROJECT_ROOT")
            p = (Path(base) / p) if base else p
        return p.resolve()

    @property
    def ingest(self) -> Path:
        return self.data / "ingest"

    @property
    def lake(self) -> Path:
        return self.data / "lake"
#


@lru_cache
def get_settings() -> LakeSettings:
    try:
        return LakeSettings()  # type: ignore[call-arg]
    except ValidationError as e:
        raise RuntimeError(
            f"{ENV_VAR} isn't set. Add it to [activation.env] in this project's pixi.toml, "
            f'e.g. {ENV_VAR} = "$PIXI_PROJECT_ROOT/../../fxt-lake/data"'
        ) from e
