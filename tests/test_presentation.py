"""ODP extractor tests — synthetic decks via ``tests/_build.py``.

The ODP extractor is a stretch goal (plan M4): no LibreOffice-generated deck
exists in the fixture set, so these tests pin the documented heuristics
(title frames, notes pages, index continuity) instead of golden output.
"""

from __future__ import annotations

from _build import odf_bytes, odp_xml

from odfkit import extract
from odfkit.render import to_markdown, to_text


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
    assert doc.slides[0].body == ["Point one", "Point two"]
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
    assert doc.slides[0].body == ["Growth is up"]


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
    assert doc.slides[1].body == ["Body only"]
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
    assert s.body == ["Revenue is up"]  # notes + field placeholders excluded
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
