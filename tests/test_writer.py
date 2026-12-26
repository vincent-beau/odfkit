"""ODT extraction: golden Markdown against the real LibreOffice fixtures, plus
block-model assertions.

Golden strings below are the reviewed output of ``odfkit <fixture> -f md`` —
if a change alters them, the diff must be explained.
"""

from pathlib import Path

import pytest
from _build import OFFICE, STYLE, meta_xml, odf_bytes, odt_xml

from odfkit import extract
from odfkit._blocks import Block, Heading, ListItem, Paragraph, Table
from odfkit.render import to_markdown, to_text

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
    assert doc.title == "Title Here"  # Title-paragraph fallback (rich.odt has no dc:title)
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


def test_empty_link_text_renders_as_lo_does() -> None:
    # 0.1.1 surfaced the href of empty/whitespace anchors, believing LO's text
    # export prints the target. Re-verified against LO 26.8 (controlled probe +
    # oracle re-run): LO prints nothing for an empty anchor and the anchor's own
    # text for a whitespace one — the December finding was a misattribution.
    # Surfacing split prose lines ("See also FIND#FIND, ...") and broke matches.
    body = (
        '<text:p>see <text:a xlink:href="https://empty"></text:a> and '
        '<text:a xlink:href="https://ws"> </text:a> done</text:p>'
    )
    doc = extract(odf_bytes("odt", odt_xml(body)))
    para = doc.blocks[0]
    assert isinstance(para, Paragraph)
    # No href leaks into the rendered text…
    assert "https://empty" not in to_text(doc)
    assert "https://empty" not in to_markdown(doc)
    # …and the whitespace anchor keeps its own visible text and link attribute.
    ws_runs = [r for r in para.runs if r.link == "https://ws"]
    assert len(ws_runs) == 1
    assert ws_runs[0].text == " "


def test_underline_style_resolution() -> None:
    # LO's HTML/RTF imports underline via character styles (verified:
    # style:text-underline-style="solid"); "none" explicitly disables it.
    styles = (
        f'<office:styles xmlns:office="{OFFICE}" xmlns:style="{STYLE}">'
        '<style:style style:name="Ul" style:family="text">'
        '<style:text-properties style:text-underline-style="solid"/>'
        "</style:style>"
        '<style:style style:name="NoUl" style:family="text">'
        '<style:text-properties style:text-underline-style="none"/>'
        "</style:style>"
        "</office:styles>"
    )
    body = (
        '<text:p>a <text:span text:style-name="Ul">underlined</text:span> '
        '<text:span text:style-name="NoUl">not</text:span> b</text:p>'
    )
    doc = extract(odf_bytes("odt", odt_xml(body), styles_xml=styles))
    para = doc.blocks[0]
    assert isinstance(para, Paragraph)
    by_text = {r.text: r for r in para.runs}
    assert by_text["underlined"].underline is True
    assert by_text["not"].underline is False
    assert "<u>underlined</u>" in to_markdown(doc)


def test_footnote_inline_placement() -> None:
    # LO-style: the <text:note> sits inside the paragraph. Its body used to
    # splice into the sentence; now it becomes a reference run plus a
    # document-level Footnote.
    body = (
        '<text:p>Before <text:note text:id="ftn1" text:note-class="footnote">'
        "<text:note-body><text:p>Footnote content here.</text:p>"
        "</text:note-body></text:note> after.</text:p>"
    )
    doc = extract(odf_bytes("odt", odt_xml(body)))
    para = doc.blocks[0]
    assert isinstance(para, Paragraph)
    refs = [r for r in para.runs if r.footnote]
    assert [r.footnote for r in refs] == ["ftn1"]
    assert refs[0].text == ""
    assert len(doc.footnotes) == 1
    assert doc.footnotes[0].id == "ftn1"
    md = to_markdown(doc)
    assert "Before [^ftn1] after." in md
    assert md.rstrip().endswith("[^ftn1]: Footnote content here.")
    # the footnote text no longer splices into the sentence
    assert "Before Footnote content here. after." not in to_text(doc)


def test_footnote_sibling_placement_and_multi_paragraph_body() -> None:
    # A note between paragraphs has no inline reference position — it must
    # still not be dropped, and a multi-paragraph body flattens into one
    # definition line.
    body = (
        "<text:p>First.</text:p>"
        '<text:note text:id="ftn2"><text:note-body>'
        "<text:p>First para.</text:p><text:p>Second para.</text:p>"
        "</text:note-body></text:note>"
        "<text:p>Second.</text:p>"
    )
    doc = extract(odf_bytes("odt", odt_xml(body)))
    assert [b.text for b in doc.blocks] == ["First.", "Second."]
    assert len(doc.footnotes) == 1
    assert doc.footnotes[0].id == "ftn2"
    assert "First para. Second para." in to_markdown(doc)


def test_footnote_separator_skipped() -> None:
    # text:note-class="separator" is an invisible page-break mark, not prose.
    body = (
        "<text:p>Text "
        '<text:note text:id="sep1" text:note-class="separator">'
        "<text:note-body><text:p>separator junk</text:p></text:note-body>"
        "</text:note> more.</text:p>"
    )
    doc = extract(odf_bytes("odt", odt_xml(body)))
    assert doc.footnotes == []
    assert "separator junk" not in to_markdown(doc)
    assert not any(r.footnote for b in doc.blocks if isinstance(b, Paragraph) for r in b.runs)


def test_note_citation_does_not_leak() -> None:
    # The citation marker inside a note body is not prose.
    body = (
        "<text:p>Text "
        '<text:note text:id="ftn3"><text:note-body>'
        "<text:note-citation>3</text:note-citation>"
        "<text:p>Real footnote.</text:p>"
        "</text:note-body></text:note> end.</text:p>"
    )
    doc = extract(odf_bytes("odt", odt_xml(body)))
    fn = doc.footnotes[0]
    assert len(fn.blocks) == 1
    assert isinstance(fn.blocks[0], Paragraph)
    assert fn.blocks[0].text == "Real footnote."


def test_idempotent_and_equal() -> None:
    a = extract(FIXTURES / "rich.odt")
    b = extract(FIXTURES / "rich.odt")
    assert to_markdown(a) == to_markdown(b)
    assert a == b  # dataclass equality, incl. nested blocks


# ---------------------------------------------------------------------------
# Regressions found by real-world corpus testing (odf-tc spec docs, LO
# HTML-import output) — kept as synthetic tests so they stay fast.
# ---------------------------------------------------------------------------
def test_meta_title_nested_under_office_meta() -> None:
    # dc:title lives under office:meta, NOT as a direct child of the
    # document-meta root. A plain find() never matched, so every title
    # silently came from the Title-paragraph fallback — and tracked LO docs
    # (which start with a Title-styled "3" editing marker) got title="3".
    content = odt_xml('<text:p text:style-name="Title">Body title para</text:p>')
    doc = extract(odf_bytes("odt", content, meta_xml=meta_xml("Meta Title")))
    assert doc.title == "Meta Title"  # meta wins over the Title paragraph


def test_paragraph_with_heading_style_chain_is_heading() -> None:
    # LO's HTML import writes <h1> as <text:p> whose style inherits from
    # Heading_20_1 (the parent style may even be undefined).
    content = odt_xml('<text:p text:style-name="P1">Top heading</text:p>')
    styles = (
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0">'
        "<office:styles>"
        '<style:style style:name="P1" style:family="paragraph"'
        ' style:parent-style-name="Heading_20_1"/>'
        "</office:styles></office:document-styles>"
    )
    doc = extract(odf_bytes("odt", content, styles_xml=styles))
    assert isinstance(doc.blocks[0], Heading)
    assert doc.blocks[0].level == 1
    assert doc.blocks[0].text == "Top heading"
    # ...and the same when the parent style is never defined at all.
    content2 = odt_xml('<text:p text:style-name="Heading_20_3">Deep</text:p>')
    doc2 = extract(odf_bytes("odt", content2))
    assert isinstance(doc2.blocks[0], Heading)
    assert doc2.blocks[0].level == 3


def test_tracked_changes_give_accept_all_view() -> None:
    # ODF change tracking: insertions stay inline (change-start/end markers);
    # deletions move to the <text:tracked-changes> side table, referenced by
    # <text:change change-id> markers in the body. Extraction is the
    # "accept all changes" view: inserted text kept, deleted text and
    # change-info comments dropped. (Found via the tracked ODF 1.4 spec
    # docs — LO's own txt export shows the revision markup instead.)
    content = odt_xml(
        "<text:p>Version 1."
        '<text:change text:change-id="c1"/>'
        '<text:change-start text:change-id="c2"/>4'
        '<text:change-end text:change-id="c2"/>'
        "</text:p>"
        "<text:tracked-changes>"
        '<text:changed-region text:id="c1">'
        "<text:deletion>"
        '<office:change-info xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:creator>Auditor</dc:creator>"
        "<text:p>SECRET DELETED TEXT</text:p>"
        "</office:change-info>"
        "<text:p>OLDVALUE</text:p>"
        "</text:deletion>"
        "</text:changed-region>"
        "</text:tracked-changes>"
    )
    doc = extract(odf_bytes("odt", content))
    assert isinstance(doc.blocks[0], Paragraph)
    assert doc.blocks[0].text == "Version 1.4"  # insertion kept
    out = to_text(doc)
    assert "SECRET DELETED TEXT" not in out  # deleted content dropped
    assert "OLDVALUE" not in out
    assert "Auditor" not in out  # change metadata dropped


@pytest.mark.parametrize(
    "container", ["table-of-content", "table-index", "object-index", "bibliography"]
)
def test_generated_index_title_and_entries_extracted(container: str) -> None:
    # LO writes rendered indexes as <text:table-of-content> (TOC),
    # <text:table-index> (lists of tables), <text:object-index> and
    # <text:bibliography> — all with the same shape. Their *-source/*-template
    # siblings are generation templates and must NOT duplicate the title
    # text. (The last three were found via the real corpus file
    # "3941 index link entry TableObject.odt": 63.6% → 100% oracle coverage.)
    content = odt_xml(
        f'<text:{container} text:name="Idx1">'
        f"<text:{container}-source>"
        "<text:index-title-template>Template Title</text:index-title-template>"
        f"</text:{container}-source>"
        "<text:index-body>"
        "<text:index-title><text:p>Index Heading</text:p></text:index-title>"
        "<text:p><text:a xlink:href='#anchor'>Entry One</text:a></text:p>"
        "</text:index-body>"
        f"</text:{container}>"
    )
    doc = extract(odf_bytes("odt", content))
    texts = [getattr(b, "text", "") for b in doc.blocks]
    assert "Index Heading" in texts  # rendered title kept
    assert "Template Title" not in texts  # generation template skipped
    assert any("Entry One" in t for t in texts)  # entry kept


def test_inline_metadata_and_comments_not_leaking() -> None:
    # Real-world regression (2026-12 campaign, formula-spec doc): embedded
    # objects carry svg:desc metadata ("formula") and paragraphs can hold
    # comments (office:annotation: author/date/body) — none is prose, but
    # the never-lose-text recursion dumped them mid-sentence (3316 svg:desc
    # leaks corpus-wide). Real text-box content inside frames must survive.
    draw = 'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"'
    svg = 'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"'
    dc = 'xmlns:dc="http://purl.org/dc/elements/1.1/"'
    content = odt_xml(
        f"<text:p>Before <draw:frame {draw} {svg}>"
        "<draw:image/>"
        "<svg:desc>formula</svg:desc>"
        "<draw:text-box><text:p>box keeps</text:p></draw:text-box>"
        "</draw:frame> middle.</text:p>"
        f"<text:p>First <office:annotation {dc}>"
        "<dc:creator>Someone</dc:creator>"
        "<dc:date>2026-01-01T00:00:00</dc:date>"
        "<text:p>hidden comment body</text:p>"
        "</office:annotation> second.</text:p>"
    )
    out = to_text(extract(odf_bytes("odt", content)))
    assert "formula" not in out  # svg:desc dropped
    assert "Someone" not in out and "2026-01-01" not in out  # comment meta dropped
    assert "hidden comment body" not in out  # comment body dropped
    assert "box keeps" in out  # real text-box content kept
    assert "Before" in out and "middle." in out  # flow text kept
    assert "First" in out and "second." in out


def test_list_header_and_footer_text_extracted() -> None:
    # LO wraps a list's intro/outro prose in <text:list-header> /
    # <text:list-footer> inside the <text:list> (150 in the corpus) —
    # _walk_list used to keep only list-item children and drop them.
    content = odt_xml(
        "<text:list>"
        "<text:list-header><text:p>Intro prose</text:p></text:list-header>"
        "<text:list-item><text:p>Item one</text:p></text:list-item>"
        "<text:list-footer><text:p>Outro prose</text:p></text:list-footer>"
        "</text:list>"
    )
    doc = extract(odf_bytes("odt", content))
    texts = [getattr(b, "text", "") for b in doc.blocks]
    assert texts[0] == "Intro prose"  # in flow order, before the items
    assert any("Item one" in t for t in texts)
    assert "Outro prose" in texts


def test_table_header_rows_wrapper_extracted() -> None:
    # ODF schema §9.1.7: rows may be wrapped in <table:table-header-rows>
    # (676 in the corpus) — _walk_table used to accept only direct
    # <table:table-row> children and silently dropped the wrapped rows.
    content = odt_xml(
        "<table:table>"
        "<table:table-header-rows>"
        "<table:table-row><table:table-cell><text:p>Hdr</text:p></table:table-cell></table:table-row>"
        "</table:table-header-rows>"
        "<table:table-row><table:table-cell><text:p>Val</text:p></table:table-cell></table:table-row>"
        "</table:table>"
    )
    doc = extract(odf_bytes("odt", content))
    table = next(b for b in doc.blocks if isinstance(b, Table))
    assert len(table.rows) == 2  # wrapped row kept, in document order
    assert _cell_text(table.rows[0][0]) == "Hdr"
    assert _cell_text(table.rows[1][0]) == "Val"


def test_unstyled_nested_list_uses_paragraph_list_style() -> None:
    # LO's HTML import emits nested <text:list> WITHOUT text:style-name;
    # the numbering scheme lives on the paragraph style's list-style-name
    # (the same signal LO itself uses). Without this, nested ordered lists
    # rendered as bullets.
    styles = (
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0">'
        "<office:styles>"
        '<text:list-style style:name="L2">'
        '<text:list-level-style-number text:level="1"/>'
        '<text:list-level-style-number text:level="2"/>'
        "</text:list-style>"
        '<style:style style:name="P4" style:family="paragraph" style:list-style-name="L2"/>'
        "</office:styles></office:document-styles>"
    )
    content = odt_xml(
        '<text:list text:style-name="L2">'
        "<text:list-item><text:p text:style-name='P4'>first</text:p>"
        "<text:list>"  # no style-name — the HTML-import shape
        "<text:list-item><text:p text:style-name='P4'>nested</text:p></text:list-item>"
        "</text:list>"
        "</text:list-item></text:list>"
    )
    doc = extract(odf_bytes("odt", content, styles_xml=styles))
    items = [b for b in doc.blocks if isinstance(b, ListItem)]
    assert [(i.text, i.level, i.ordered) for i in items] == [
        ("first", 0, True),
        ("nested", 1, True),
    ]
