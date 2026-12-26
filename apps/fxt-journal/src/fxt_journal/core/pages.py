"""Pages of a period (spec 06): analysis pages, the summary page, the reveal page. No Qt.

Pages are data: a strategy describes them, the app lays them out. Everything a user makes stays
keyed by row id, never by page, so a strategy may move rows between pages without losing anything.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from .rows import ROW_ID_PATTERN, PanelRow, RowId

PageId = Annotated[str, StringConstraints(pattern=ROW_ID_PATTERN)]
SUMMARY = "summary"
REVEAL = "reveal"
OTHER = "other"                     # rows the strategy dropped that still hold user content
RESERVED_PAGE_IDS = frozenset({SUMMARY, REVEAL, OTHER})


class AnalysisPage(BaseModel):
    id: PageId
    title: str
    rows: list[PanelRow]


class GridCell(BaseModel):
    row: RowId                      # an analysis row shown in this cell
    col_span: int = Field(1, ge=1)
    row_span: int = Field(1, ge=1)


class SummaryGrid(BaseModel):
    columns: int = Field(2, ge=1, le=6)          # at full width; fewer when narrow
    min_cell_width: int = Field(360, ge=160)     # logical px
    cell_height: int = Field(280, ge=120)        # logical px per grid row
    cells: list[GridCell] = []                   # empty = every analysis row, in page order


class SummaryPage(BaseModel):
    title: str = "Summary"
    grid: SummaryGrid = SummaryGrid()
    rows: list[PanelRow] = []                    # summary-only panels below the grid
    show_row_notes: bool = True                  # grid cells show the start of the row's notes


class PeriodPages(BaseModel):
    analysis: list[AnalysisPage]
    summary: SummaryPage = SummaryPage()
    allow_early_reveal: bool = False             # True: Reveal is offered on every pre-reveal page

    def all_rows(self) -> list[PanelRow]:
        """Every row of the period: analysis pages in order, then summary rows."""
        return [r for p in self.analysis for r in p.rows] + list(self.summary.rows)

    def page_of(self, row_id: str) -> str | None:
        for page in self.analysis:
            if any(r.id == row_id for r in page.rows):
                return page.id
        if any(r.id == row_id for r in self.summary.rows):
            return SUMMARY
        return None

    def grid_cells(self) -> list[GridCell]:
        if self.summary.grid.cells:
            return list(self.summary.grid.cells)
        return [GridCell(row=r.id) for p in self.analysis for r in p.rows]

    def page_ids(self) -> list[str]:
        """Pre-reveal pages in sidebar order (without the reveal page)."""
        return [p.id for p in self.analysis] + [SUMMARY]


def single_page(rows: list[PanelRow], title: str = "Analysis") -> PeriodPages:
    """The default for strategies that only describe rows."""
    return PeriodPages(analysis=[AnalysisPage(id="analysis", title=title, rows=rows)])


def validate_pages(pages: PeriodPages) -> list[tuple[str | None, str]]:
    """Structural checks for one period's pages: [(row or page id, message)]. Empty = valid."""
    issues: list[tuple[str | None, str]] = []
    if not pages.analysis:
        issues.append((None, "at least one analysis page is required"))
    page_ids: set[str] = set()
    for page in pages.analysis:
        if page.id in RESERVED_PAGE_IDS:
            issues.append((page.id, f"page id '{page.id}' is reserved"))
        if page.id in page_ids:
            issues.append((page.id, "duplicate page id"))
        page_ids.add(page.id)
    row_ids: set[str] = set()
    for row in pages.all_rows():
        if row.id in row_ids:
            issues.append((row.id, "duplicate row id (row ids must be unique across all pages)"))
        if row.id in page_ids or row.id in RESERVED_PAGE_IDS:
            issues.append((row.id, "row id clashes with a page id"))
        row_ids.add(row.id)
    call_keys: set[str] = set()
    for row in pages.all_rows():
        if row.call is None:
            continue
        if row.call.key in call_keys:
            issues.append((row.id, f"call key '{row.call.key}' is used by two rows"))
        call_keys.add(row.call.key)
        values = [o.value for o in row.call.options]
        if len(set(values)) != len(values):
            issues.append((row.id, "call options must have different values"))
    analysis_rows = {r.id for p in pages.analysis for r in p.rows}
    columns = pages.summary.grid.columns
    seen: set[str] = set()
    for cell in pages.summary.grid.cells:
        if cell.row not in analysis_rows:
            issues.append((cell.row, "summary grid cell names a row that isn't on an analysis page"))
        if cell.row in seen:
            issues.append((cell.row, "summary grid shows this row twice"))
        if cell.col_span > columns:
            issues.append((cell.row, f"grid cell spans {cell.col_span} columns but the grid has {columns}"))
        seen.add(cell.row)
    return issues
