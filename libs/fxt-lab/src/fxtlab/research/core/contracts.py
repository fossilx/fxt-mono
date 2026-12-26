"""Table contracts (component contract spec §6).

A contract fixes what one kind of stage table looks like: core columns and dtypes, which
columns the builder adds, the unique key, sort order, the time column used for year
partitions and coverage, and extra invariant checks. The builder validates every
implementation output against it before anything is written.

Validation happens in two steps:

1. ``check_output`` on what the implementation returned: builder-owned columns must be absent.
2. ``validate`` on the finalized frame (after the builder added its columns): core columns
   present with the right dtypes and nullability, key unique, sorted, custom checks. Core
   columns are moved first, extras follow in their original order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import polars as pl

from .meta import CheckRecord


def _rec(name: str, ok: bool, detail: str = "") -> CheckRecord:
    return CheckRecord(name=name, status="pass" if ok else "fail", detail=detail)

__all__ = ["Check", "Column", "ContractError", "TableContract"]


class ContractError(ValueError):
    def __init__(self, contract: str, records: list[CheckRecord]):
        self.records = records
        failed = [f"{r.name}: {r.detail}" if r.detail else r.name for r in records if not r.ok]
        super().__init__(f"{contract} contract failed: " + "; ".join(failed))


@dataclass(frozen=True)
class Column:
    name: str
    dtype: pl.DataType | type[pl.DataType] | None   # None = any dtype (checked by the kind)
    nullable: bool = False
    description: str = ""


# A check returns True / False, or a string (non-empty = failure detail).
Check = tuple[str, Callable[[pl.DataFrame], bool | str]]


@dataclass(frozen=True)
class TableContract:
    name: str
    columns: tuple[Column, ...]
    builder_columns: tuple[str, ...] = ()  # added by the builder, forbidden in implementation output
    key: tuple[str, ...] = ()  # unique together
    sort: tuple[str, ...] = ()
    time_column: str | None = None  # coverage; also the year partition when partition_by_year
    partition_by_year: bool = True
    checks: tuple[Check, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        names = [c.name for c in self.columns]
        if len(set(names)) != len(names):
            raise ValueError(f"{self.name}: duplicate column names")
        for col in (*self.builder_columns, *self.key, *self.sort):
            if col not in names:
                raise ValueError(f"{self.name}: {col!r} isn't a contract column")
        if self.time_column is not None and self.time_column not in names:
            raise ValueError(f"{self.name}: time_column {self.time_column!r} isn't a column")
        if self.partition_by_year and self.time_column is None:
            raise ValueError(f"{self.name}: partition_by_year needs a time_column")

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.columns)

    def describe(self) -> dict:
        return {
            "name": self.name,
            "columns": [
                {"name": c.name, "dtype": "any" if c.dtype is None else str(c.dtype), "nullable": c.nullable,
                 "builder": c.name in self.builder_columns, "description": c.description}
                for c in self.columns
            ],
            "key": list(self.key),
            "sort": list(self.sort),
            "time_column": self.time_column,
            "partition_by_year": self.partition_by_year,
            "checks": [name for name, _ in self.checks],
        }

    # --- step 1 ---------------------------------------------------------------------------

    def check_output(self, df: pl.DataFrame) -> None:
        clash = [c for c in self.builder_columns if c in df.columns]
        if clash:
            raise ContractError(
                self.name,
                [_rec("no_builder_columns", False, f"implementation returned builder-owned {clash}")],
            )

    # --- step 2 ---------------------------------------------------------------------------

    def validate(self, df: pl.DataFrame) -> tuple[pl.DataFrame, tuple[CheckRecord, ...]]:
        records: list[CheckRecord] = []

        missing = [c.name for c in self.columns if c.name not in df.columns]
        records.append(_rec("core_columns", not missing, f"missing {missing}" if missing else ""))
        if missing:
            raise ContractError(self.name, records)

        bad_types = [
            f"{c.name}: {df.schema[c.name]} != {c.dtype}"
            for c in self.columns
            if c.dtype is not None and not _dtype_matches(df.schema[c.name], c.dtype)
        ]
        records.append(_rec("dtypes", not bad_types, "; ".join(bad_types)))

        nulls = [c.name for c in self.columns if not c.nullable and df[c.name].null_count() > 0]
        records.append(_rec("no_nulls", not nulls, f"nulls in {nulls}" if nulls else ""))

        if self.key:
            dup = df.height - df.select(self.key).unique().height
            records.append(_rec("key_unique", dup == 0, f"{dup} duplicate {list(self.key)}" if dup else ""))

        if self.sort and df.height > 1:
            ok = df.select(self.sort).equals(df.select(self.sort).sort(self.sort))
            records.append(_rec("sorted", ok, "" if ok else f"not sorted by {list(self.sort)}"))

        if not any(not r.ok for r in records):
            for name, fn in self.checks:
                try:
                    result = fn(df)
                except Exception as exc:  # a crashing check is a failed check
                    result = f"check raised {type(exc).__name__}: {exc}"
                passed = result is True or result == ""
                detail = "" if passed else ("" if result is False else str(result))
                records.append(_rec(name, passed, detail))

        if any(not r.ok for r in records):
            raise ContractError(self.name, records)

        core = list(self.column_names)
        extras = [c for c in df.columns if c not in core]
        return df.select(core + extras), tuple(records)


def _dtype_matches(actual: pl.DataType, expected: pl.DataType | type[pl.DataType]) -> bool:
    if isinstance(expected, type):
        return actual.base_type() == expected  # e.g. pl.Datetime matches any time unit / zone
    return actual == expected
