"""ODP extractor tests — synthetic decks via ``tests/_build.py``.

The ODP extractor is a stretch goal (plan M4): no LibreOffice-generated deck
exists in the fixture set, so these tests pin the documented heuristics
(title frames, notes pages, index continuity) and the block-model slide body
(tables, nested lists, run formatting) instead of golden output.
"""

from __future__ import annotations

from _build import odf_bytes, odp_xml

from odfkit import extract
from odfkit._blocks import Block, Heading, ListItem, Paragraph, Table
from odfkit.render import to_markdown, to_text


def _texts(blocks: list[Block]) -> list[str]:
    """Plain text of the non-empty paragraph-like blocks (test helper)."""
    out: list[str] = []
    for b in blocks:
        if isinstance(b, Table):
            continue
        t = "".join(r.text for r in b.runs)
        if t.strip():
            out.append(t)
    return out


def _plain(blocks: list[Block]) -> str:
    return " ".join(_texts(blocks))


def _page(style: str | None, frames: str) -> str:
    attr = f' draw:style-name="{style}"' if style else ""
    return f"<draw:page{attr}>{frames}</draw:page>"


def test_basic_slides() -> None:
    pages = _page(
        None,
        '<draw:frame presentation:class="title"><text:p>Intro</text:p></draw:frame>'
        "<draw:frame><text:p>Point one</text:p><text:p>Point two</text:p></draw:frame>",
    ) + _page(
        None,
        '<draw:frame presentation:class="title"><text:p>Wrap up</text:p></draw:frame>',
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert doc.kind == "odp"
    assert [s.index for s in doc.slides] == [0, 1]
    assert doc.slides[0].title == "Intro"
    assert _texts(doc.slides[0].body) == ["Point one", "Point two"]
    assert doc.slides[1].title == "Wrap up"
    assert doc.slides[1].body == []


def test_title_detected_from_style_name() -> None:
    # No presentation:class — the "subtitle" style name is the only signal.
    pages = _page(
        None,
        '<draw:frame draw:style-name="Subtitle"><text:p>Quarterly</text:p></draw:frame>'
        "<draw:frame><text:p>Growth is up</text:p></draw:frame>",
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert doc.slides[0].title == "Quarterly"
    assert _texts(doc.slides[0].body) == ["Growth is up"]


def test_notes_page_attached_without_index_gap() -> None:
    # Regression: skipped notes pages must not consume slide indices —
    # a title-less slide after a notes page used to render as "Slide 3".
    pages = (
        _page(
            None,
            '<draw:frame presentation:class="title"><text:p>One</text:p></draw:frame>',
        )
        + _page("Notes", "<draw:frame><text:p>Speaker aside</text:p></draw:frame>")
        + _page(None, "<draw:frame><text:p>Body only</text:p></draw:frame>")
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert [s.index for s in doc.slides] == [0, 1]
    assert doc.slides[0].notes == "Speaker aside"
    assert doc.slides[1].title is None
    assert _texts(doc.slides[1].body) == ["Body only"]
    assert "## Slide 2" in to_markdown(doc)


def test_consecutive_notes_pages_concatenate() -> None:
    pages = (
        _page(
            None,
            '<draw:frame presentation:class="title"><text:p>T</text:p></draw:frame>',
        )
        + _page("Notes", "<draw:frame><text:p>First</text:p></draw:frame>")
        + _page("Notes", "<draw:frame><text:p>Second</text:p></draw:frame>")
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert len(doc.slides) == 1
    assert doc.slides[0].notes == "First Second"


def test_notes_before_first_slide_is_dropped() -> None:
    pages = _page("Notes", "<draw:frame><text:p>Too early</text:p></draw:frame>") + _page(
        None,
        '<draw:frame presentation:class="title"><text:p>Real</text:p></draw:frame>',
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert len(doc.slides) == 1
    assert doc.slides[0].notes is None


def test_inline_notes_section_and_field_placeholders() -> None:
    # Real-world regression (2026-12 phase 2, LibreOffice 26.8 deck): modern
    # LO puts speaker notes in a <presentation:notes> CHILD of the slide page
    # (not a separate page), and page-number placeholders carry the literal
    # display text ("<numéro>") inside <text:page-number> field elements —
    # neither is slide content.
    pages = (
        "<draw:page>"
        '<draw:frame presentation:class="title"><text:p>Quarterly</text:p></draw:frame>'
        "<draw:frame><text:p>Revenue is up</text:p></draw:frame>"
        '<draw:frame presentation:class="page-number"><text:p>'
        "<text:span><text:page-number>&lt;number&gt;</text:page-number></text:span>"
        "</text:p></draw:frame>"
        "<presentation:notes>"
        '<draw:frame presentation:class="notes"><text:p>Ask about margins.</text:p></draw:frame>'
        '<draw:frame presentation:class="page-number"><text:p>'
        "<text:page-number>&lt;numéro&gt;</text:page-number>"
        "</text:p></draw:frame>"
        "</presentation:notes>"
        "</draw:page>"
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert len(doc.slides) == 1
    s = doc.slides[0]
    assert s.title == "Quarterly"
    assert _texts(s.body) == ["Revenue is up"]  # notes + field placeholders excluded
    assert s.notes == "Ask about margins."


def test_markdown_and_text_rendering() -> None:
    pages = _page(
        None,
        '<draw:frame draw:style-name="Subtitle"><text:p>Quarterly</text:p></draw:frame>'
        "<draw:frame><text:p>Growth is up</text:p></draw:frame>",
    ) + _page("Notes", "<draw:frame><text:p>Extra context</text:p></draw:frame>")
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert to_markdown(doc) == "## Quarterly\n\nGrowth is up\n\n*Notes: Extra context*"
    assert to_text(doc) == "Quarterly\n\nGrowth is up\n\nNotes: Extra context"


def test_empty_presentation_degrades() -> None:
    doc = extract(odf_bytes("odp", odp_xml("")))
    assert doc.kind == "odp"
    assert doc.slides == []
    assert to_markdown(doc) == ""


def test_table_in_slide_is_a_table_block() -> None:
    # Fidelity win over the old strings-only body: the grid survives as a
    # Table block and renders as a Markdown table (2026-12 slide-fidelity).
    pages = _page(
        None,
        "<draw:frame><draw:text-box>"
        "<table:table><table:table-row>"
        "<table:table-cell><text:p>H1</text:p></table:table-cell>"
        "<table:table-cell><text:p>H2</text:p></table:table-cell>"
        "</table:table-row><table:table-row>"
        "<table:table-cell><text:p>a</text:p></table:table-cell>"
        "<table:table-cell><text:p>b</text:p></table:table-cell>"
        "</table:table-row></table:table>"
        "</draw:text-box></draw:frame>",
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    body = doc.slides[0].body
    assert len(body) == 1
    assert isinstance(body[0], Table)
    grid = [[_plain(cell) for cell in row] for row in body[0].rows]
    assert grid == [["H1", "H2"], ["a", "b"]]
    md = to_markdown(doc)
    assert "| H1 | H2 |" in md
    assert "| a | b |" in md


def test_nested_list_levels_survive() -> None:
    # The old strings-only walk flattened nesting away; levels must ride
    # through as ListItem levels (same machinery as ODT lists).
    pages = _page(
        None,
        "<draw:frame><draw:text-box><text:list>"
        "<text:list-item><text:p>top</text:p>"
        "<text:list><text:list-item><text:p>nested</text:p></text:list-item></text:list>"
        "</text:list-item></text:list>"
        "</draw:text-box></draw:frame>",
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    items = [b for b in doc.slides[0].body if isinstance(b, ListItem)]
    assert [i.level for i in items] == [0, 1]
    assert _plain(doc.slides[0].body) == "top nested"


def test_slide_comments_never_leak() -> None:
    # office:annotation bodies are comments, not slide content. The ODT path
    # skips them inline and at block level; the structural slide walk must
    # skip them too (pre-existing leak in the old strings-only walk as well).
    pages = _page(
        None,
        "<draw:frame><draw:text-box>"
        "<text:p>Visible slide text.</text:p>"
        '<office:annotation xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:creator>Bob</dc:creator>"
        "<text:p>SECRET COMMENT BODY</text:p>"
        "</office:annotation>"
        "</draw:text-box></draw:frame>",
    )
    doc = extract(odf_bytes("odp", odp_xml(pages)))
    assert _plain(doc.slides[0].body) == "Visible slide text."


def test_heading_links_and_bold_survive_in_slides() -> None:
    # text:h inside a slide was silently dropped by the strings-only walk
    # (never-lose-text); run formatting and links now ride the writer
    # machinery instead of collapsing to plain strings.
    styles = (
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
        'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0">'
        '<office:styles><style:style style:name="T1" style:family="text">'
        '<style:text-properties fo:font-weight="bold"/></style:style></office:styles></office:document-styles>'
    )
    pages = _page(
        None,
        "<draw:frame><draw:text-box>"
        "<text:h>Slide heading</text:h>"
        '<text:p>See <text:span text:style-name="T1">bold</text:span> and '
        '<text:a xlink:href="http://x.example">the link</text:a> end.</text:p>'
        "</draw:text-box></draw:frame>",
    )
    doc = extract(odf_bytes("odp", odp_xml(pages), styles_xml=styles))
    body = doc.slides[0].body
    assert isinstance(body[0], Heading)
    assert _plain([body[0]]) == "Slide heading"
    para = body[1]
    assert isinstance(para, Paragraph)
    assert [r.text for r in para.runs if r.bold] == ["bold"]
    links = [r for r in para.runs if r.link]
    assert [r.text for r in links] == ["the link"]
    assert links[0].link == "http://x.example"
