"""Renderers: Markdown escaping/grouping, plain text, JSON round-trip.

All three consume the block model only — extractors never format (agents.md
§2 rule 4), so these tests build synthetic Documents rather than files.
"""

import json

from odfkit import Document, Heading, ListItem, Paragraph, Run, Sheet, Table
from odfkit.render import to_json, to_markdown, to_text


def _doc(*blocks) -> Document:
    return Document(kind="odt", blocks=list(blocks))


def test_markdown_escapes_pipes_in_cells() -> None:
    doc = _doc(
        Table(
            rows=[
                [[Paragraph(runs=[Run("a|b")])], [Paragraph(runs=[Run("c")])]],
                [[Paragraph(runs=[Run("d")])], [Paragraph(runs=[Run("e|f")])]],
            ]
        )
    )
    md = to_markdown(doc)
    # Pipes inside cell text are escaped; the table stays well-formed.
    assert md == "| a\\|b | c |\n| --- | --- |\n| d | e\\|f |"


def test_markdown_newlines_in_cells_become_br() -> None:
    doc = _doc(
        Table(
            rows=[
                [[Paragraph(runs=[Run("line1\nline2")])]],
            ]
        )
    )
    assert "line1<br>line2" in to_markdown(doc)


def test_markdown_list_grouping_and_indent() -> None:
    doc = _doc(
        ListItem(level=0, ordered=True, runs=[Run("one")]),
        ListItem(level=0, ordered=True, runs=[Run("two")]),
        ListItem(level=1, ordered=False, runs=[Run("sub")]),
        Paragraph(runs=[Run("after")]),
    )
    md = to_markdown(doc)
    # Consecutive list items join with a single newline (stay one list);
    # non-list blocks are separated by a blank line.
    assert "1. one\n1. two\n  - sub\n\nafter" in md


def test_heading_markers_no_double_emphasis() -> None:
    doc = _doc(Heading(level=3, runs=[Run("Head")]))
    assert to_markdown(doc) == "### Head"


def test_plain_text_strips_markdown() -> None:
    doc = _doc(
        Heading(level=2, runs=[Run("Head")]),
        Paragraph(runs=[Run("bold ", bold=True), Run("norm")]),
    )
    assert to_text(doc) == "Head\nbold norm"


def test_plain_text_sheet_is_tab_separated() -> None:
    doc = Document(kind="ods", sheets=[Sheet(name="S", rows=[["a", "b"], ["c", "d"]])])
    assert to_text(doc) == "# S\n\na\tb\nc\td"


def test_markdown_sheet_header() -> None:
    doc = Document(kind="ods", sheets=[Sheet(name="S", rows=[["a", "b"], ["c", "d"]])])
    md = to_markdown(doc)
    assert md.startswith("## S\n\n| a | b |\n| --- | --- |\n| c | d |")


def test_json_roundtrip() -> None:
    doc = _doc(Paragraph(runs=[Run("x", bold=True)]))
    data = json.loads(to_json(doc))
    assert data == {
        "kind": "odt",
        "title": None,
        "blocks": [
            {
                "runs": [
                    {
                        "text": "x",
                        "bold": True,
                        "italic": False,
                        "strikethrough": False,
                        "link": None,
                    }
                ]
            }
        ],
        "sheets": [],
        "slides": [],
    }


def test_empty_document_renders_empty() -> None:
    doc = Document(kind="odt")
    assert to_markdown(doc) == ""
    assert to_text(doc) == ""
    assert json.loads(to_json(doc))["blocks"] == []


def test_render_is_deterministic() -> None:
    doc = _doc(
        Paragraph(runs=[Run("a"), Run("b", italic=True)]),
        Table(rows=[[[Paragraph(runs=[Run("c")])]]]),
    )
    assert to_markdown(doc) == to_markdown(doc)
    assert to_text(doc) == to_text(doc)
