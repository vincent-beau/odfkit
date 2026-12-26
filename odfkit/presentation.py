"""ODP (``.odp``) presentation extractor — **stretch goal / best-effort**.

Slides are ``draw:page`` elements. Title/body are pulled from text frames with
style/class heuristics. Speaker notes come from two shapes:

- modern LibreOffice (verified 26.8): a ``<presentation:notes>`` **child** of
  the slide page, holding frames with ``presentation:class="notes"``;
- the older convention (pinned by test): a separate notes *page* whose style
  name contains "notes" — attached to the previous slide.

Field placeholders (``<text:page-number>`` whose content is the literal
``<numéro>``/``<number>`` display string) are never content and are skipped.

Slide bodies use the block model: the same writer machinery that processes
``office:text`` runs inside the drawing containers (frames, text boxes, custom
shapes), so tables become :class:`~odfkit._blocks.Table` blocks, nested lists
keep their levels, ``text:h`` is no longer dropped, and run formatting
(bold/italic/links) survives. Title and notes remain plain strings.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from ._blocks import Block, Document, Footnote, Slide, Table
from ._namespaces import q
from ._styles import StyleResolver
from .writer import (
    _BLOCK_LOCAL,
    _INDEX_CONTAINER_LOCALS,
    _TEXT_INDEX_TITLE,
    _TEXT_NOTE,
    _local,
    _process_block,
)

__all__ = ["extract_odp"]

_DRAW_PAGE = q("draw", "page")
_DRAW_FRAME = q("draw", "frame")
_DRAW_TEXT_BOX = q("draw", "text-box")
_TEXT_P = q("text", "p")
_PRES_CLASS = q("presentation", "class")
_PRES_NOTES = q("presentation", "notes")
_OFFICE_ANNOTATION = q("office", "annotation")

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


def _annotation_ids(page: ET.Element) -> frozenset[int]:
    """Ids of every element inside the page's ``office:annotation`` comments.

    Comment bodies are ``text:p`` elements like any other — a structural walk
    must not visit them (the writer skips annotations inline and at block
    level; this is the ODP-side equivalent). Only ``office:`` annotations
    exist in the ODF spec and across the corpus.
    """
    ids: set[int] = set()
    for el in page.iter():
        if el.tag == _OFFICE_ANNOTATION:
            ids.update(id(e) for e in el.iter())
    return frozenset(ids)


def _skip_ids(page: ET.Element) -> frozenset[int]:
    """Ids of subtrees that are never content: notes sections + comments."""
    return _notes_section_ids(page) | _annotation_ids(page)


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


def _slide_blocks(
    page: ET.Element,
    resolver: StyleResolver,
    skip: frozenset[int],
    footnotes: list[Footnote],
) -> list[Block]:
    """Body blocks of one slide.

    Walks the page tree, recursing through the drawing containers (frames,
    text boxes, custom shapes, groups) and delegating block-level elements to
    the writer's processor — the same machinery that handles ``office:text`` —
    so tables, nested lists and run formatting survive instead of flattening.
    Elements in *skip* (the notes section) are not visited.
    """
    blocks: list[Block] = []

    def walk(el: ET.Element) -> None:
        for child in el:
            if id(child) in skip:
                continue
            tag = child.tag
            if (
                _local(tag) in _BLOCK_LOCAL
                or _local(tag) in _INDEX_CONTAINER_LOCALS
                or tag == _TEXT_INDEX_TITLE
                or tag == _TEXT_NOTE  # collect, never splice footnote text into the slide
            ):
                _process_block(child, resolver, blocks, 0, footnotes)
            else:
                walk(child)

    walk(page)
    return blocks


def _block_text(block: Block) -> str:
    """Plain text of a paragraph-like block (``""`` for tables)."""
    if isinstance(block, Table):
        return ""
    return "".join(run.text for run in block.runs).strip()


def extract_odp(content_root: ET.Element, resolver: StyleResolver) -> Document:
    """Extract an ODP :class:`Document` (best-effort) from ``content.xml``."""
    slides: list[Slide] = []
    footnotes: list[Footnote] = []
    for page in (p for p in content_root.iter() if p.tag == _DRAW_PAGE):
        style_name = resolver.normalize(page.get(q("draw", "style-name")) or "").lower()
        # Old-style notes page: attach its text to the previous slide.
        if "notes" in style_name:
            if slides:
                note_text = " ".join(_page_lines(page, _skip_ids(page)))
                if note_text:
                    prev = slides[-1]
                    prev.notes = f"{prev.notes} {note_text}".strip() if prev.notes else note_text
            continue
        skip = _skip_ids(page)
        notes = _notes_from_section(page)
        blocks = _slide_blocks(page, resolver, skip, footnotes)
        title = _find_title(page, resolver, skip)
        if title is not None:
            # The title's own paragraph(s) are the title, not body — drop
            # blocks whose text equals it (same rule as the old strings-only
            # walk; other content is never dropped for matching).
            blocks = [b for b in blocks if _block_text(b) != title]
        # Index counts slides, not raw pages — skipped notes pages must not
        # create gaps (the renderer's "Slide N" fallback reads this).
        slides.append(Slide(index=len(slides), title=title, body=blocks, notes=notes))
    return Document(kind="odp", slides=slides, footnotes=footnotes)
