"""Renderers: Markdown escaping/grouping, plain text, JSON round-trip.

All three consume the block model only — extractors never format, so these
tests build synthetic Documents rather than files.
"""

import json

from odfkit import Document, Footnote, Heading, ListItem, Paragraph, Run, Sheet, Table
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


def test_markdown_merges_adjacent_same_format_runs() -> None:
    # LO splits prose into many spans; adjacent identical formatting must
    # render as one emphasis, not **a****b**.
    doc = _doc(Paragraph(runs=[Run("a", bold=True), Run("b", bold=True)]))
    assert to_markdown(doc) == "**ab**"


def test_markdown_merges_run_chain_of_three() -> None:
    doc = _doc(Paragraph(runs=[Run("a", bold=True), Run("b", bold=True), Run("c", bold=True)]))
    assert to_markdown(doc) == "**abc**"


def test_markdown_underline_marker() -> None:
    # Markdown has no underline syntax; the renderer emits the HTML <u> tag,
    # which every Markdown renderer passes through.
    doc = _doc(Paragraph(runs=[Run("x", underline=True)]))
    assert to_markdown(doc) == "<u>x</u>"
    # Adjacent same-format runs merge into one marker (run-merge invariant).
    doc = _doc(Paragraph(runs=[Run("a", underline=True), Run("b", underline=True)]))
    assert to_markdown(doc) == "<u>ab</u>"
    # Different formatting never merges; bold+underline nests.
    doc = _doc(Paragraph(runs=[Run("a", underline=True), Run("b", bold=True)]))
    assert to_markdown(doc) == "<u>a</u>**b**"
    doc = _doc(Paragraph(runs=[Run("x", bold=True, underline=True)]))
    assert to_markdown(doc) == "<u>**x**</u>"


def test_markdown_merges_adjacent_italic_and_strike_runs() -> None:
    ital = _doc(Paragraph(runs=[Run("a", italic=True), Run("b", italic=True)]))
    assert to_markdown(ital) == "*ab*"
    strike = _doc(Paragraph(runs=[Run("a", strikethrough=True), Run("b", strikethrough=True)]))
    assert to_markdown(strike) == "~~ab~~"


def test_markdown_merges_adjacent_link_runs() -> None:
    doc = _doc(Paragraph(runs=[Run("cli", link="https://x"), Run("ck", link="https://x")]))
    assert to_markdown(doc) == "[click](https://x)"


def test_markdown_does_not_merge_different_format_runs() -> None:
    doc = _doc(Paragraph(runs=[Run("a", bold=True), Run("b")]))
    assert to_markdown(doc) == "**a**b"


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
                        "underline": False,
                        "link": None,
                        "footnote": None,
                    }
                ]
            }
        ],
        "sheets": [],
        "slides": [],
        "footnotes": [],
    }


def test_footnote_rendering() -> None:
    # Reference runs render as GFM markers inline; definitions land at the
    # document end. Plain text keeps the flow clean and appends a section.
    doc = Document(
        kind="odt",
        blocks=[Paragraph(runs=[Run("Before "), Run("", footnote="ftn1"), Run(" after.")])],
        footnotes=[Footnote(id="ftn1", blocks=[Paragraph(runs=[Run("Note text.")])])],
    )
    md = to_markdown(doc)
    assert "Before [^ftn1] after." in md
    assert md.rstrip().endswith("[^ftn1]: Note text.")
    txt = to_text(doc)
    assert "Before  after." in txt  # no inline marker in plain text
    assert "Footnotes:\n[ftn1] Note text." in txt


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
