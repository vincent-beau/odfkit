"""ODS extraction: golden Markdown against the real fixture, value-type
dispatch, merge/padding semantics, and the repeat-expansion budget.
"""

import time
from pathlib import Path

from _build import odf_bytes, ods_xml

from odfkit import extract
from odfkit._limits import MAX_EXPANDED_CELLS
from odfkit.render import to_markdown

FIXTURES = Path(__file__).parent / "fixtures"

DATA_MD = """\
## Sheet1

| Header | Num | Date |
| --- | --- | --- |
| row | 42.5 | 2026-01-15 |
|  | 85 |  |
| pct | 0.25 |  |
| merged cells here |  |  |
|  |  |  |
|  | skip |  |"""


def test_data_golden() -> None:
    assert to_markdown(extract(FIXTURES / "data.ods")) == DATA_MD


def test_sheet_structure_and_formula_cache() -> None:
    doc = extract(FIXTURES / "data.ods")
    assert doc.kind == "ods"
    assert len(doc.sheets) == 1
    sheet = doc.sheets[0]
    assert sheet.name == "Sheet1"
    assert sheet.rows[0] == ["Header", "Num", "Date"]
    # B3 held "=B2*2": the cached result, never the formula expression.
    assert sheet.rows[2][1] == "85"
    # Used range trimmed: rectangular, no LibreOffice width padding.
    assert all(len(r) == 3 for r in sheet.rows)


def test_value_type_dispatch() -> None:
    sheets = (
        '<table:table table:name="T">'
        "<table:table-row>"
        '<table:table-cell office:value-type="float" office:value="1.5"/>'
        '<table:table-cell office:value-type="percentage" office:value="0.25"/>'
        '<table:table-cell office:value-type="currency" office:value="9.99"'
        ' office:string-value="10 EUR"/>'
        '<table:table-cell office:value-type="date" office:date-value="2026-01-15"/>'
        '<table:table-cell office:value-type="boolean" office:boolean-value="true"/>'
        '<table:table-cell office:value-type="string"><text:p>hi</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
    )
    doc = extract(odf_bytes("ods", ods_xml(sheets)))
    # Raw values, not localized formats (v1 scope): currency stays 9.99.
    assert doc.sheets[0].rows[0] == ["1.5", "0.25", "9.99", "2026-01-15", "true", "hi"]


def test_covered_cell_keeps_following_cells_aligned() -> None:
    # Anchor (A) + covered (B) + content (C): the covered cell must still be
    # counted, or C would land in column B.
    sheets = (
        '<table:table table:name="S">'
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>m</text:p></table:table-cell>'
        "<table:covered-table-cell/>"
        '<table:table-cell office:value-type="string"><text:p>c</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
    )
    doc = extract(odf_bytes("ods", ods_xml(sheets)))
    assert doc.sheets[0].rows == [["m", "", "c"]]


def test_trailing_padding_collapsed() -> None:
    # LibreOffice pads trailing empty columns with number-columns-repeated
    # (e.g. 16381); that must collapse to one blank, then trim to used range.
    sheets = (
        '<table:table table:name="S">'
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>a</text:p></table:table-cell>'
        '<table:table-cell table:number-columns-repeated="16381"/>'
        "</table:table-row>"
        "</table:table>"
    )
    doc = extract(odf_bytes("ods", ods_xml(sheets)))
    assert doc.sheets[0].rows == [["a"]]


def test_empty_sheet() -> None:
    doc = extract(odf_bytes("ods", ods_xml('<table:table table:name="Empty"/>')))
    assert doc.sheets[0].rows == []


def test_repeat_bomb_stays_bounded() -> None:
    # A few-hundred-byte ODS demanding 10^9-fold expansion must stay bounded
    # and fast — this exact shape took down docling's ODS reader (833-byte
    # file, docling#5485). Budget stops expansion; it never hangs or raises.
    bomb = (
        '<table:table table:name="Bomb">'
        '<table:table-row table:number-rows-repeated="1000000000">'
        '<table:table-cell office:value-type="string" table:number-columns-repeated="1000000000">'
        "<text:p>x</text:p></table:table-cell>"
        "</table:table-row>"
        "</table:table>"
    )
    start = time.perf_counter()
    doc = extract(odf_bytes("ods", ods_xml(bomb)))
    elapsed = time.perf_counter() - start
    rows = doc.sheets[0].rows
    cells = sum(len(r) for r in rows)
    assert cells <= MAX_EXPANDED_CELLS
    assert elapsed < 2.0


def test_thousand_row_sheet_under_2s() -> None:
    # agents.md §5.5 performance smoke: 1000 rows extract in under 2 s.
    rows = []
    for i in range(1000):
        cells = "".join(
            f'<table:table-cell office:value-type="float" office:value="{j + i}"/>'
            for j in range(5)
        )
        # Plus LibreOffice-style trailing padding on every row.
        pad = '<table:table-cell table:number-columns-repeated="16381"/>'
        rows.append(f"<table:table-row>{cells}{pad}</table:table-row>")
    sheets = f'<table:table table:name="Big">{"".join(rows)}</table:table>'
    start = time.perf_counter()
    doc = extract(odf_bytes("ods", ods_xml(sheets)))
    elapsed = time.perf_counter() - start
    sheet = doc.sheets[0]
    assert len(sheet.rows) == 1000
    assert all(len(r) == 5 for r in sheet.rows)
    assert elapsed < 2.0


def test_large_literal_sheet_not_truncated() -> None:
    # Real-world regression (2026-12 phase 2): a genuine 50k-row LO-generated
    # sheet hit the old flat budget (which counted literal cells too) and was
    # silently truncated at ~16.6k rows. The budget now counts repeat
    # expansion only — literal cells are bounded by the part-size cap instead.
    n_rows = 17_000  # × 6 cells = 102k literal cells > MAX_EXPANDED_CELLS
    rows = "".join(
        "<table:table-row>"
        + '<table:table-cell office:value-type="string"><text:p>v</text:p></table:table-cell>' * 6
        + "</table:table-row>"
        for _ in range(n_rows)
    )
    doc = extract(odf_bytes("ods", ods_xml(f'<table:table table:name="Big">{rows}</table:table>')))
    assert len(doc.sheets[0].rows) == n_rows
