"""Settings descriptions for generated forms. No Qt.

A settings *section* is a flat pydantic model; each field becomes one form row. Form hints go in
`Field(json_schema_extra={...})`:

    step: float            spin step for numbers
    decimals: int          shown decimals for floats
    unit: str              shown after the number ("px")
    labels: {value: str}   display names for Literal choices
    null_label: str        name of the None value of an optional field (default "Auto")
    choices_from: str      a choice list the shell provides ("themes", "ui_fonts", "mono_fonts")
    restart: bool          takes effect after a restart
    disabled_if: str       key of a bool setting in the same section that disables this one
    group: str             sub-heading inside the section

Only the keys the user changed are stored; a key that no longer validates is ignored and
reported, never fatal.
"""

from __future__ import annotations

import types
from dataclasses import dataclass
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError

FieldKind = Literal["bool", "int", "float", "choice", "text"]
HINTS = ("step", "decimals", "unit", "null_label", "choices_from", "restart", "disabled_if", "group")


class FieldInfo(BaseModel):
    key: str
    title: str
    description: str = ""
    kind: FieldKind
    default: Any = None
    nullable: bool = False
    null_label: str = "Auto"
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    decimals: int | None = None
    unit: str = ""
    choices: list[dict[str, Any]] = []          # [{"value", "label"}]
    choices_from: str = ""
    restart: bool = False
    disabled_if: str = ""
    group: str = ""


class SectionInfo(BaseModel):
    id: str
    title: str
    description: str = ""
    fields: list[FieldInfo] = []


@dataclass(frozen=True)
class SettingsSection:
    """A section an app adds to the settings dialog."""

    id: str
    title: str
    model: type[BaseModel]
    description: str = ""

    def info(self) -> SectionInfo:
        return SectionInfo(id=self.id, title=self.title, description=self.description, fields=describe(self.model))


def _title(key: str) -> str:
    words = key.split(".")[-1].replace("_", " ")
    return words[:1].upper() + words[1:]


def _unwrap_optional(ann: Any) -> tuple[Any, bool]:
    if get_origin(ann) in (Union, types.UnionType):
        args = [a for a in get_args(ann) if a is not type(None)]
        if len(args) == 1 and len(get_args(ann)) == 2:
            return args[0], True
    return ann, False


def describe(model: type[BaseModel]) -> list[FieldInfo]:
    """One FieldInfo per field of a flat settings model (nested models are not supported)."""
    out: list[FieldInfo] = []
    for key, f in model.model_fields.items():
        extra = dict(f.json_schema_extra) if isinstance(f.json_schema_extra, dict) else {}
        ann, nullable = _unwrap_optional(f.annotation)
        info: dict[str, Any] = {
            "key": key,
            "title": f.title or _title(key),
            "description": f.description or "",
            "default": f.get_default(call_default_factory=True),
            "nullable": nullable,
        }
        if get_origin(ann) is Literal:
            labels = extra.get("labels", {})
            info["kind"] = "choice"
            info["choices"] = [{"value": v, "label": labels.get(v, str(v))} for v in get_args(ann)]
        elif ann is bool:
            info["kind"] = "bool"
        elif ann is int:
            info["kind"] = "int"
        elif ann is float:
            info["kind"] = "float"
        elif ann is str:
            info["kind"] = "choice" if extra.get("choices_from") else "text"
        else:
            raise TypeError(f"setting '{key}': unsupported type {ann!r} for a generated form")
        for m in f.metadata:
            for attr, name in (("ge", "minimum"), ("gt", "minimum"), ("le", "maximum"), ("lt", "maximum")):
                v = getattr(m, attr, None)
                if v is not None:
                    info[name] = float(v)
        info.update({name: extra[name] for name in HINTS if name in extra})
        out.append(FieldInfo(**info))
    return out


def clean_layer(model: type[BaseModel], layer: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Keep the keys of `layer` that validate; return (kept, problems)."""
    kept: dict[str, Any] = {}
    problems: list[str] = []
    for key, value in layer.items():
        if key not in model.model_fields:
            problems.append(f"unknown setting '{key}'")
            continue
        try:
            kept[key] = model.model_validate({**kept, key: value}).model_dump(mode="json")[key]
        except ValidationError as exc:
            problems.append(f"'{key}': {exc.errors()[0]['msg']}")
    return kept, problems


def resolve(model: type[BaseModel], user: dict[str, Any] | None = None) -> BaseModel:
    """The settings in effect: the user's values over the model's defaults."""
    kept, _ = clean_layer(model, user or {})
    return model.model_validate(kept)


def validate_value(model: type[BaseModel], key: str, value: Any, base: dict[str, Any] | None = None) -> Any:
    """The JSON value stored for `key`; raises ValueError with a readable message."""
    if key not in model.model_fields:
        raise ValueError(f"unknown setting '{key}'")
    try:
        return model.model_validate({**(base or {}), key: value}).model_dump(mode="json")[key]
    except ValidationError as exc:
        title = model.model_fields[key].title or _title(key)
        raise ValueError(f"{title}: {exc.errors()[0]['msg']}") from None
