#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual_studies`: structured study results

    res = StudyResults(study="manual_studies/p01_breakouts", config=cfg.model_dump(mode="json"),
                       config_hash=cfg.hash, tables={"tests": tests, ...}, summary={...})
    path = res.save(root)          # root/<config_hash>/summary.json, brief.md, <table>.parquet
    res = StudyResults.load(path)
    print(res.brief())             # compact markdown: config, headline numbers, top findings

The point of the fixed shape: a batch run over many pairs and open times
writes one folder per config, and anything downstream (a comparison notebook,
a script, or an LLM asked to review the findings) reads the same files.
`brief()` is meant to be small enough to paste into, or send to, an LLM as is.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

__all__ = ["StudyResults", "markdown_table"]

SUMMARY_FILE = "summary.json"
BRIEF_FILE = "brief.md"


def _fmt(v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v).replace("|", "\\|")


def markdown_table(df: pl.DataFrame, max_rows: int = 20) -> str:
    """ A plain markdown table (no extra dependency). """
    if df.is_empty():
        return "_(none)_"
    rows = df.head(max_rows).rows()
    out = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * df.width]
    out += ["| " + " | ".join(_fmt(v) for v in r) + " |" for r in rows]
    if df.height > max_rows:
        out.append(f"\n_{df.height - max_rows} more rows not shown_")
    return "\n".join(out)


@dataclass
class StudyResults:
    study: str
    config: dict[str, Any]
    config_hash: str
    tables: dict[str, pl.DataFrame] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    #: names of the tables `brief()` shows, in order, with the columns to show (None = all)
    brief_tables: dict[str, list[str] | None] = field(default_factory=dict)
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    #!-- files
    def save(self, root: Path) -> Path:
        out = Path(root) / self.config_hash
        out.mkdir(parents=True, exist_ok=True)
        for name, df in self.tables.items():
            df.write_parquet(out / f"{name}.parquet")
        meta = {"study": self.study, "config_hash": self.config_hash, "created": self.created,
                "config": self.config, "summary": self.summary, "tables": sorted(self.tables),
                "brief_tables": self.brief_tables}
        (out / SUMMARY_FILE).write_text(json.dumps(meta, indent=2, default=str))
        (out / BRIEF_FILE).write_text(self.brief())
        return out

    @classmethod
    def load(cls, path: Path) -> StudyResults:
        path = Path(path)
        meta = json.loads((path / SUMMARY_FILE).read_text())
        tables = {n: pl.read_parquet(path / f"{n}.parquet") for n in meta["tables"]}
        return cls(study=meta["study"], config=meta["config"], config_hash=meta["config_hash"],
                   tables=tables, summary=meta["summary"], brief_tables=meta.get("brief_tables", {}),
                   created=meta["created"])

    #!-- reading
    def brief(self, max_rows: int = 15) -> str:
        """ Markdown a person or an LLM can read without the notebook. """
        lines = [f"# {self.study} · {self.config_hash}", "", f"_created {self.created}_", "", "## Config", "",
                 "```json", json.dumps(self.config, indent=1, default=str), "```", "", "## Summary", ""]
        lines += [f"- **{k}**: {_fmt(v)}" for k, v in self.summary.items()]
        for name, cols in self.brief_tables.items():
            df = self.tables.get(name)
            if df is None:
                continue
            lines += ["", f"## {name}", "", markdown_table(df.select(cols) if cols else df, max_rows)]
        return "\n".join(lines) + "\n"
