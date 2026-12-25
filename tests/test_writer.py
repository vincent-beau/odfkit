"""ODT extraction: golden Markdown against the real LibreOffice fixtures, plus
block-model assertions.

Golden strings below are the reviewed output of ``odfkit <fixture> -f md`` —
if a change alters them, the diff must be explained (agents.md §5.2).
"""

from pathlib import Path

from odfkit import extract
from odfkit._blocks import Block, Heading, ListItem, Paragraph, Table
from odfkit.render import to_markdown

FIXTURES = Path(__file__).parent / "fixtures"

RICH_MD = """\
# Title Here

# Heading One

Normal paragraph with **bold** and *italic*~~ and strike~~

## Heading Two

1. First item
1. Second item
- Bullet A
- Bullet B

| H1 | H2 | H3 |
| --- | --- | --- |
| a | b | c |"""

MERGE_MD = """\
# MergeTest

| A | B | C |
| --- | --- | --- |
| merged-across |  |  |
| x | y | z |"""

EDGE_MD = """\
# EdgeCases

1. Level one A
  1. Level two A
1. Level one B

| cell A1 | cell B1 |
| --- | --- |
| nested-x nested-y | cell D1 |

Visit [the link](https://example.com)"""


def _cell_text(cell: list[Block]) -> str:
    """Concatenate a table cell's blocks (flattened, like the renderers)."""
    return " ".join(getattr(b, "text", "") for b in cell)


def test_rich_golden() -> None:
    assert to_markdown(extract(FIXTURES / "rich.odt")) == RICH_MD


def test_merge_golden() -> None:
    assert to_markdown(extract(FIXTURES / "merge.odt")) == MERGE_MD


def test_edge_golden() -> None:
    assert to_markdown(extract(FIXTURES / "edge.odt")) == EDGE_MD


def test_title_and_heading_levels() -> None:
    doc = extract(FIXTURES / "rich.odt")
    assert doc.kind == "odt"
    assert doc.title == "Title Here"  # from meta.xml dc:title
    headings = [b for b in doc.blocks if isinstance(b, Heading)]
    # Title style → level 1; "Heading One" → 1; "Heading Two" → 2.
    assert [h.level for h in headings] == [1, 1, 2]
    assert [h.text for h in headings] == ["Title Here", "Heading One", "Heading Two"]


def test_inline_formatting_runs() -> None:
    doc = extract(FIXTURES / "rich.odt")
    para = next(b for b in doc.blocks if isinstance(b, Paragraph))
    assert para.text == "Normal paragraph with bold and italic and strike"
    # The golden Markdown pins the exact placement; here we only require that
    # each flag survives into at least one run.
    assert any(r.bold for r in para.runs)
    assert any(r.italic for r in para.runs)
    assert any(r.strikethrough for r in para.runs)


def test_list_items_and_levels() -> None:
    doc = extract(FIXTURES / "rich.odt")
    items = [b for b in doc.blocks if isinstance(b, ListItem)]
    assert [(i.text, i.ordered) for i in items] == [
        ("First item", True),
        ("Second item", True),
        ("Bullet A", False),
        ("Bullet B", False),
    ]
    assert all(i.level == 0 for i in items)


def test_flattened_nested_list_levels() -> None:
    # LibreOffice imports the nested docx list as *sibling* <text:list>
    # elements; the level must come from the style chain ("Numbering 2").
    doc = extract(FIXTURES / "edge.odt")
    items = [b for b in doc.blocks if isinstance(b, ListItem)]
    assert [(i.text, i.level) for i in items] == [
        ("Level one A", 0),
        ("Level two A", 1),
        ("Level one B", 0),
    ]
    assert all(i.ordered for i in items)


def test_merged_cells_counted_for_width() -> None:
    doc = extract(FIXTURES / "merge.odt")
    table = next(b for b in doc.blocks if isinstance(b, Table))
    assert len(table.rows) == 3
    assert all(len(row) == 3 for row in table.rows)  # covered cells counted
    assert _cell_text(table.rows[1][0]) == "merged-across"
    assert _cell_text(table.rows[1][1]) == ""
    assert _cell_text(table.rows[1][2]) == ""


def test_nested_table_inside_cell() -> None:
    doc = extract(FIXTURES / "edge.odt")
    table = next(b for b in doc.blocks if isinstance(b, Table))
    nested = [b for b in table.rows[1][0] if isinstance(b, Table)]
    assert len(nested) == 1
    assert _cell_text(nested[0].rows[0][0]) == "nested-x"
    assert _cell_text(nested[0].rows[0][1]) == "nested-y"


def test_hyperlink_run() -> None:
    doc = extract(FIXTURES / "edge.odt")
    para = next(b for b in doc.blocks if isinstance(b, Paragraph) and "link" in b.text)
    link_runs = [r for r in para.runs if r.link]
    assert [r.text for r in link_runs] == ["the link"]
    assert link_runs[0].link == "https://example.com"


def test_idempotent_and_equal() -> None:
    a = extract(FIXTURES / "rich.odt")
    b = extract(FIXTURES / "rich.odt")
    assert to_markdown(a) == to_markdown(b)
    assert a == b  # dataclass equality, incl. nested blocks
