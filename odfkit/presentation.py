"""ODP (``.odp``) presentation extractor — **stretch goal / best-effort**.

Slides are ``draw:page`` elements. Title/body are pulled from text frames with
style/class heuristics; speaker-notes pages (a LibreOffice convention, not
spec-standardised) are detected by a "notes" style name and attached to the
previous slide. This is deliberately simple — validate against a real
LibreOffice-generated ``.odp`` before relying on it (see plan M4).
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


def _frame_text(frame: ET.Element) -> str:
    return " ".join(t for t in ("".join(p.itertext()).strip() for p in frame.iter(_TEXT_P)) if t)


def _page_lines(page: ET.Element) -> list[str]:
    return [t for t in ("".join(p.itertext()).strip() for p in page.iter(_TEXT_P)) if t]


def _find_title(page: ET.Element, resolver: StyleResolver) -> str | None:
    for frame in page.iter():
        if frame.tag not in (_DRAW_FRAME, _DRAW_TEXT_BOX):
            continue
        cls = (frame.get(_PRES_CLASS) or "").lower()
        style = resolver.normalize(frame.get(q("draw", "style-name")) or "").lower()
        if cls == "title" or "title" in style or "subtitle" in style:
            txt = _frame_text(frame)
            if txt:
                return txt
    return None


def extract_odp(content_root: ET.Element, resolver: StyleResolver) -> Document:
    """Extract an ODP :class:`Document` (best-effort) from ``content.xml``."""
    slides: list[Slide] = []
    for page in (p for p in content_root.iter() if p.tag == _DRAW_PAGE):
        style_name = resolver.normalize(page.get(q("draw", "style-name")) or "").lower()
        lines = _page_lines(page)
        # Notes page: attach its text to the previous slide instead of emitting.
        if "notes" in style_name:
            if slides:
                note_text = " ".join(lines)
                if note_text:
                    prev = slides[-1]
                    prev.notes = f"{prev.notes} {note_text}".strip() if prev.notes else note_text
            continue
        title = _find_title(page, resolver)
        body = [ln for ln in lines if ln != title]
        # Index counts slides, not raw pages — skipped notes pages must not
        # create gaps (the renderer's "Slide N" fallback reads this).
        slides.append(Slide(index=len(slides), title=title, body=body, notes=None))
    return Document(kind="odp", slides=slides)
