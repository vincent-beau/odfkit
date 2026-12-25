"""ODS (``.ods``) spreadsheet extractor: sheets → cell values → block model.

Walks ``office:body/office:spreadsheet/table:table`` (one per sheet). Cell values
are dispatched on ``office:value-type``; formula cells are read via their cached
``office:value`` (never evaluated — ``agents.md`` §6). Merged cells appear as
``table:covered-table-cell`` (blank, but counted for width). LibreOffice pads
trailing empty columns with a huge ``table:number-columns-repeated`` (e.g. 16381)
which is collapsed, and the used range is trimmed so output stays rectangular and
bounded (the 1000-row perf smoke test depends on this).
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from ._blocks import Document, Sheet
from ._limits import MAX_EXPANDED_CELLS
from ._namespaces import q

__all__ = ["extract_ods"]

_OFFICE_BODY = q("office", "body")
_OFFICE_SPREADSHEET = q("office", "spreadsheet")
_TABLE = q("table", "table")
_TABLE_ROW = q("table", "table-row")
_TABLE_CELL = q("table", "table-cell")
_COVERED_CELL = q("table", "covered-table-cell")
_TEXT_P = q("text", "p")

# An empty cell repeated more than this many columns is trailing padding
# (LibreOffice fills the sheet width), collapsed to a single blank. Real merges
# and interior gaps are far smaller. ``shortcut:`` heuristic; upgrade if a
# generator emits legitimate >100-column interior gaps.
_PADDING_THRESHOLD = 100
_MAX_COL_REPEAT = 1000  # hard cap on any single cell's horizontal expansion
_MAX_ROW_REPEAT = 1000


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _int_attr(elem: ET.Element, name: str, default: int, cap: int) -> int:
    raw = elem.get(name)
    if raw is None:
        return default
    try:
        return max(1, min(int(raw), cap))
    except ValueError:
        return default


def _cell_value(cell: ET.Element) -> str:
    """Render one cell's value to a string, dispatching on ``office:value-type``.

    Emits raw values (``office:value`` etc.), not localized number formats — v1
    scope. Formula cells carry their cached result in ``office:value``, so they
    are handled by the same dispatch.
    """
    vt = cell.get(q("office", "value-type"))
    if vt in ("float", "percentage", "currency"):
        val = cell.get(q("office", "value"))
        if val is not None:
            return val
    elif vt == "date":
        val = cell.get(q("office", "date-value")) or cell.get(q("office", "value"))
        if val:
            return val
    elif vt == "time":
        val = cell.get(q("office", "time-value")) or cell.get(q("office", "value"))
        if val:
            return val
    elif vt == "boolean":
        bv = cell.get(q("office", "boolean-value"))
        if bv is not None:
            return bv
    # string / unknown / missing value-type → paragraph text (or string-value).
    paras = ["".join(p.itertext()) for p in cell if p.tag == _TEXT_P]
    txt = "\n".join(t for t in paras if t != "")
    if txt:
        return txt
    sv = cell.get(q("office", "string-value"))
    if sv:
        return sv
    return "".join(cell.itertext()).strip()


def _walk_sheet(sheet: ET.Element) -> Sheet:
    name = sheet.get(q("table", "name")) or ""
    rows: list[list[str]] = []
    # The budget counts only cells *created by repeat expansion* — the DoS
    # vector of _limits.py (a few hundred bytes asking for billions of cells).
    # Literal XML cells are bounded by the part-size cap instead, so a
    # legitimate big sheet (LO pads every row to ~16k columns) is never
    # silently truncated: real-world 50k-row file hit the old flat budget.
    expanded = 0
    for row in sheet:
        if row.tag != _TABLE_ROW:
            continue
        row_repeat = _int_attr(row, q("table", "number-rows-repeated"), 1, _MAX_ROW_REPEAT)
        cells: list[str] = []
        for cell in row:
            if cell.tag not in (_TABLE_CELL, _COVERED_CELL):
                continue
            col_repeat = _int_attr(cell, q("table", "number-columns-repeated"), 1, _MAX_COL_REPEAT)
            covered = cell.tag == _COVERED_CELL
            val = "" if covered else _cell_value(cell)
            # Collapse trailing padding: an empty cell repeated past the
            # threshold fills the remaining sheet width and is noise.
            if not covered and val == "" and col_repeat > _PADDING_THRESHOLD:
                take = 1
            else:
                take = col_repeat
            # Budget the expansion beyond the literal cell only; when it runs
            # out, repeats collapse to 1 — content is kept, expansion stops.
            extra = min(take - 1, MAX_EXPANDED_CELLS - expanded)
            cells.extend([val] * (1 + extra))
            expanded += extra
        # Duplicate the row as often as the remaining budget allows.
        width = len(cells)
        if width:
            copies = min(row_repeat, 1 + max(0, MAX_EXPANDED_CELLS - expanded) // width)
        else:
            # Empty rows cost no cells; cap them by row count instead.
            copies = min(row_repeat, MAX_EXPANDED_CELLS - len(rows))
        for _ in range(max(0, copies)):
            rows.append(list(cells))
        expanded += width * max(0, copies - 1)
    return Sheet(name=name, rows=_trim(rows))


def _trim(rows: list[list[str]]) -> list[list[str]]:
    """Trim trailing empty rows, then pad/trim each row to the used width."""
    # Drop trailing rows that are entirely blank.
    while rows and all(c == "" for c in rows[-1]):
        rows.pop()
    if not rows:
        return []
    # Used width = last column index holding non-empty content, across ALL rows
    # (must be a max — a later short row must not shrink an earlier wide one).
    width = 0
    for r in rows:
        last = -1
        for i, c in enumerate(r):
            if c != "":
                last = i
        width = max(width, last + 1)
    # Pad/trim every row to that width.
    return [(r + [""] * width)[:width] for r in rows]


def extract_ods(content_root: ET.Element) -> Document:
    """Extract an ODS :class:`Document` from a parsed ``content.xml`` root."""
    sheets: list[Sheet] = []
    body = content_root.find(_OFFICE_BODY)
    if body is not None:
        ss = body.find(_OFFICE_SPREADSHEET)
        if ss is not None:
            for sheet in ss:
                if sheet.tag == _TABLE:
                    sheets.append(_walk_sheet(sheet))
    return Document(kind="ods", sheets=sheets)
