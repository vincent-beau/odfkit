"""ODP (``.odp``) presentation extractor — **stretch goal / best-effort**.

Slides are ``draw:page`` elements. Title/body are pulled from text frames with
style/class heuristics. Speaker notes come from two shapes:

- modern LibreOffice (verified 26.8): a ``<presentation:notes>`` **child** of
  the slide page, holding frames with ``presentation:class="notes"``;
- the older convention (pinned by test): a separate notes *page* whose style
  name contains "notes" — attached to the previous slide.

Field placeholders (``<text:page-number>`` whose content is the literal
``<numéro>``/``<number>`` display string) are never content and are skipped.
This is deliberately simple — table cells and list nesting inside slides are
flattened to body lines (the Slide model is strings-only).
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from ._blocks import Document, Slide
from ._namespaces import q
from ._styles import StyleResolver

__all__ = ["extract_odp"]

_DRAW_PAGE = q("draw", "page")
_DRAW_FRAME = q("draw", "frame")
_DRAW_TEXT_BOX = q("draw", "text-box")
_TEXT_P = q("text", "p")
_PRES_CLASS = q("presentation", "class")
_PRES_NOTES = q("presentation", "notes")

# Field elements whose text content is a display placeholder ("<numéro>",
# "<number>", …), not document content.
_FIELD_TAGS = frozenset({q("text", "page-number"), q("text", "page-count")})


def _para_text(p: ET.Element) -> str:
    """Paragraph text, minus any field-placeholder subtrees."""
    parts: list[str] = []

    def walk(e: ET.Element) -> None:
        if e.tag in _FIELD_TAGS:
            return
        if e.text:
            parts.append(e.text)
        for child in e:
            walk(child)
            if child.tail:
                parts.append(child.tail)

    walk(p)
    return "".join(parts).strip()


def _notes_section_ids(page: ET.Element) -> frozenset[int]:
    """Ids of every element in the page's ``<presentation:notes>`` child."""
    section = page.find(_PRES_NOTES)
    return frozenset(id(e) for e in section.iter()) if section is not None else frozenset()


def _notes_from_section(page: ET.Element) -> str | None:
    """Speaker notes from the ``<presentation:notes>`` child (LO 26+ shape)."""
    section = page.find(_PRES_NOTES)
    if section is None:
        return None
    parts: list[str] = []
    for frame in section.iter(_DRAW_FRAME):
        cls = (frame.get(_PRES_CLASS) or "").lower()
        if cls and cls != "notes":
            continue  # page-number / date-time / footer placeholders
        for p in frame.iter(_TEXT_P):
            t = _para_text(p)
            if t:
                parts.append(t)
    return " ".join(parts) if parts else None


def _page_lines(page: ET.Element, skip: frozenset[int]) -> list[str]:
    lines: list[str] = []
    for p in page.iter(_TEXT_P):
        if id(p) in skip:
            continue
        t = _para_text(p)
        if t:
            lines.append(t)
    return lines


def _find_title(page: ET.Element, resolver: StyleResolver, skip: frozenset[int]) -> str | None:
    for frame in page.iter():
        if frame.tag not in (_DRAW_FRAME, _DRAW_TEXT_BOX) or id(frame) in skip:
            continue
        cls = (frame.get(_PRES_CLASS) or "").lower()
        style = resolver.normalize(frame.get(q("draw", "style-name")) or "").lower()
        if cls == "title" or "title" in style or "subtitle" in style:
            txt = _frame_text(frame)
            if txt:
                return txt
    return None


def _frame_text(frame: ET.Element) -> str:
    return " ".join(t for t in ("".join(p.itertext()).strip() for p in frame.iter(_TEXT_P)) if t)


def extract_odp(content_root: ET.Element, resolver: StyleResolver) -> Document:
    """Extract an ODP :class:`Document` (best-effort) from ``content.xml``."""
    slides: list[Slide] = []
    for page in (p for p in content_root.iter() if p.tag == _DRAW_PAGE):
        style_name = resolver.normalize(page.get(q("draw", "style-name")) or "").lower()
        # Old-style notes page: attach its text to the previous slide.
        if "notes" in style_name:
            if slides:
                note_text = " ".join(_page_lines(page, _notes_section_ids(page)))
                if note_text:
                    prev = slides[-1]
                    prev.notes = f"{prev.notes} {note_text}".strip() if prev.notes else note_text
            continue
        skip = _notes_section_ids(page)
        notes = _notes_from_section(page)
        lines = _page_lines(page, skip)
        title = _find_title(page, resolver, skip)
        body = [ln for ln in lines if ln != title]
        # Index counts slides, not raw pages — skipped notes pages must not
        # create gaps (the renderer's "Slide N" fallback reads this).
        slides.append(Slide(index=len(slides), title=title, body=body, notes=notes))
    return Document(kind="odp", slides=slides)
