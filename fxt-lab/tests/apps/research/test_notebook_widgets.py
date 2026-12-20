""" Notebook hygiene: a marimo widget created in a cell that depends on other cells is
    recreated (its value reset) whenever they change. For a run button that means a
    click can be lost: the cell reading `.value` first re-runs the out-of-date cell that
    makes the button, and the new button reads False. So run buttons live in cells that
    depend on nothing but `mo`. """
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3] / "src" / "fxtlab" / "apps" / "research"
NOTEBOOKS = sorted(ROOT.rglob("*.marimo.py"))


def _cells(path: Path):
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.FunctionDef) and any("cell" in ast.unparse(d) for d in node.decorator_list):
            yield node


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: str(p.relative_to(ROOT)))
def test_run_buttons_are_never_recreated(path):
    for cell in _cells(path):
        if "mo.ui.run_button(" in ast.unparse(cell):
            deps = [a.arg for a in cell.args.args if a.arg != "mo"]
            assert not deps, f"{path.name}: run_button created in a cell that depends on {deps}"


def test_found_notebooks():
    assert len(NOTEBOOKS) >= 6
