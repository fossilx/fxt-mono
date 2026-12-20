#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core`

Core of the component system (component contract spec, 2026-11-28): everything a
component needs to be declared, identified, wired, validated and stored.
Components themselves live in `fxtlab.research.components.<kind>`.
"""

from .cache import CACHE_KEY_TYPE, CacheContext, cache_key
from .builder import BuildError, BuildResult, DataSource, build, input_keys, plan_key
from .component import (
    BuildContext,
    ComponentConfig,
    ComponentError,
    ComponentRegistry,
    component,
    components,
)
from .contracts import Column, ContractError, TableContract
from .hashing import (
    ARTIFACT_KEY_TYPE,
    HASH_LEN,
    HashRuleError,
    artifact_key,
    canonical_json,
    check_hash_rules,
    config_hash,
    is_hash,
)
from .inputs import Bars, External, InputDecl, InputNotDeclared, Inputs, Loaded, Ticks, Upstream
from .kinds import HARNESS_KINDS, STAGE_KINDS, Kind
from .meta import RESEARCH_MODELS, ArtifactMeta, CheckRecord, FileRef, MetaIntegrityError, SymbolKey
from .preview import Preview, preview
from .paths import ArtifactFileKey, ArtifactYearKey, Research
from .store import (
    ArtifactCollisionError,
    read_artifact,
    read_meta,
    read_metas,
    stale_inputs,
    write_artifact_set,
)

__all__ = [
    "ARTIFACT_KEY_TYPE", "CACHE_KEY_TYPE", "HARNESS_KINDS", "HASH_LEN", "RESEARCH_MODELS", "STAGE_KINDS",
    "ArtifactCollisionError", "ArtifactFileKey", "ArtifactMeta", "ArtifactYearKey", "Bars",
    "BuildContext", "CacheContext", "BuildError", "BuildResult", "CheckRecord", "Column", "ComponentConfig",
    "ComponentError", "ComponentRegistry", "ContractError", "DataSource", "External", "FileRef",
    "HashRuleError", "InputDecl", "InputNotDeclared", "Inputs", "Kind", "Loaded",
    "MetaIntegrityError", "Preview", "Research", "SymbolKey", "TableContract", "Ticks", "Upstream",
    "artifact_key", "build", "cache_key", "canonical_json", "check_hash_rules", "component", "components",
    "config_hash", "input_keys", "is_hash", "plan_key", "preview", "read_artifact", "read_meta",
    "read_metas", "stale_inputs", "write_artifact_set",
]
