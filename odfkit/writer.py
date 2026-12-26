"""ODT (``.odt``) text extractor: walks ``office:text`` into the block model.

Produces :class:`~odfkit._blocks.Paragraph` / :class:`Heading` / :class:`ListItem`
/ :class:`Table` blocks. Never emits Markdown — that is ``render.py``'s job.
Degrades gracefully on unknown elements.

The caller (:func:`odfkit.extract`) builds a :class:`StyleResolver` from both
``content.xml`` and the optional ``styles.xml`` part and passes it in, so list
styles and named paragraph styles resolve regardless of which part they live in.
"""

from __future__ import annotations

from collections.abc import Iterator
from xml.etree import ElementTree as ET

from ._blocks import Block, Document, Footnote, Heading, ListItem, Paragraph, Run, Table
from ._limits import MAX_EXPANDED_CELLS, MAX_TEXT_SPACES, clamp_int
from ._namespaces import q
from ._styles import StyleResolver

__all__ = ["extract_odt"]

_TEXT_P = q("text", "p")
_TEXT_H = q("text", "h")
_TEXT_LIST = q("text", "list")
_TEXT_LIST_ITEM = q("text", "list-item")
_TEXT_SPAN = q("text", "span")
_TEXT_A = q("text", "a")
_TEXT_S = q("text", "s")
_TEXT_TAB = q("text", "tab")
_TEXT_LINE_BREAK = q("text", "line-break")
_TEXT_SECTION = q("text", "section")
_TEXT_NOTE = q("text", "note")
_TEXT_LIST_HEADER = q("text", "list-header")
_TEXT_LIST_FOOTER = q("text", "list-footer")
_TEXT_INDEX_TITLE = q("text", "index-title")
_TEXT_INDEX_BODY = q("text", "index-body")
_TABLE = q("table", "table")
_TABLE_ROW = q("table", "table-row")
_TABLE_HEADER_ROWS = q("table", "table-header-rows")
_TABLE_CELL = q("table", "table-cell")
_COVERED_CELL = q("table", "covered-table-cell")
_OFFICE_BODY = q("office", "body")
_OFFICE_TEXT = q("office", "text")

# Local names treated as block-level when walking unknown nodes (recurse rather
# than drop). Kept small on purpose.
_BLOCK_LOCAL = frozenset({"p", "h", "list", "table", "section"})

# Inline subtrees that are metadata or display placeholders, never prose:
# object/image descriptions (svg:desc/svg:title — 3316 "formula"/"Figure N"
# leaks in the corpus alone), comments (office:annotation — author/date/body
# would land mid-sentence), and page-number/page-count fields (their content
# is the literal "<number>" display string — ODP footers/notes carry them).
# Their tails still belong to the flow and are kept.
_SKIP_INLINE_SUBTREES = frozenset(
    {
        q("svg", "desc"),
        q("svg", "title"),
        q("office", "annotation"),
        q("text", "page-number"),
        q("text", "page-count"),
    }
)

# Generated-index containers (ODF spec §19): table of contents, table/object
# lists, bibliography. All share the shape  <container> → *-source /
# *-template (generation templates, skipped) + rendered index-title /
# index-body. Found via the corpus: table-of-content (TOC), table-index
# (lists of tables), object-index, bibliography.
_INDEX_CONTAINER_LOCALS = frozenset(
    {"table-of-content", "table-index", "object-index", "bibliography"}
)


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _collect_note(
    note_elem: ET.Element, resolver: StyleResolver, footnotes: list[Footnote]
) -> str | None:
    """Record one ``<text:note>`` as a :class:`Footnote` in *footnotes*.

    Returns the reference id, or ``None`` when the element is not a footnote:
    separators (``text:note-class="separator"`` — invisible page-break marks)
    and notes without a body carry no content. The body is walked with the
    block machinery, so lists/tables inside a footnote survive; a
    ``text:note-citation`` child is not prose and is skipped as unknown.
    """
    if (note_elem.get(q("text", "note-class")) or "footnote") == "separator":
        return None
    body = note_elem.find(q("text", "note-body"))
    if body is None:
        return None
    note_id = note_elem.get(q("text", "id")) or f"ftn{len(footnotes) + 1}"
    blocks: list[Block] = []
    for child in body:
        _process_block(child, resolver, blocks, 0, footnotes)
    footnotes.append(Footnote(id=note_id, blocks=blocks))
    return note_id


def _inline_runs(
    elem: ET.Element,
    base: dict[str, bool],
    resolver: StyleResolver,
    link: str | None,
    footnotes: list[Footnote],
) -> list[Run]:
    """Flatten an element's inline content into :class:`Run` spans.

    Captures ``.text`` *and* every child's ``.tail`` — dropping tails is the
    classic cause of vanished words. Resolves bold/italic/strike/underline
    from character styles and hyperlinks from ``<text:a>``. Footnote
    references become empty runs carrying the note id.
    """
    runs: list[Run] = []

    def add(text: str, fmt: dict[str, bool], href: str | None) -> None:
        if text:
            runs.append(
                Run(
                    text=text,
                    bold=fmt["bold"],
                    italic=fmt["italic"],
                    strikethrough=fmt["strikethrough"],
                    underline=fmt["underline"],
                    link=href,
                )
            )

    add(elem.text or "", base, link)
    for child in elem:
        tag = child.tag
        if tag == _TEXT_SPAN:
            fmt = resolver.char_format(child.get(q("text", "style-name")))
            runs.extend(_inline_runs(child, fmt, resolver, link, footnotes))
        elif tag == _TEXT_A:
            href = child.get(q("xlink", "href"))
            sub = _inline_runs(child, base, resolver, href or link, footnotes)
            if href and not any(r.text.strip() for r in sub):
                # Empty visible text: surface the target so the URL is not
                # lost — LO prints the href for such links (oracle-campaign
                # finding: title-page boilerplate URLs).
                sub = [Run(text=href, link=href)]
            runs.extend(sub)
        elif tag == _TEXT_NOTE:
            note_id = _collect_note(child, resolver, footnotes)
            if note_id is not None:
                runs.append(Run(text="", footnote=note_id))
        elif tag == _TEXT_S:  # <text:s> = one or more spaces (c clamped: expansion vector)
            n = clamp_int(child.get(q("text", "c")), MAX_TEXT_SPACES)
            add(" " * (1 if n is None else n), base, link)
        elif tag == _TEXT_TAB:
            add("\t", base, link)
        elif tag == _TEXT_LINE_BREAK:
            add("\n", base, link)
        elif tag == _TEXT_SECTION:
            runs.extend(_inline_runs(child, base, resolver, link, footnotes))
        elif tag in _SKIP_INLINE_SUBTREES:
            pass  # metadata: object descriptions / comments, not prose
        else:
            runs.extend(_inline_runs(child, base, resolver, link, footnotes))  # never lose text
        add(child.tail or "", base, link)
    return runs


def _paragraph_runs(
    p_elem: ET.Element, resolver: StyleResolver, footnotes: list[Footnote]
) -> list[Run]:
    base = resolver.char_format(p_elem.get(q("text", "style-name")))
    return _inline_runs(p_elem, base, resolver, None, footnotes)


def _process_block(
    elem: ET.Element,
    resolver: StyleResolver,
    blocks: list[Block],
    depth: int,
    footnotes: list[Footnote],
) -> None:
    """Handle one block-level element, appending the resulting block(s)."""
    tag = elem.tag
    if tag == _TEXT_P:
        style_name = elem.get(q("text", "style-name"))
        if resolver.is_title_style(style_name):
            blocks.append(Heading(level=1, runs=_paragraph_runs(elem, resolver, footnotes)))
        else:
            # A text:p can be a heading when its style chain is a heading
            # style (LO's HTML import writes <h1> this way). '#' marks the
            # heading, so like the text:h path the runs stay unformatted.
            lvl = resolver.paragraph_heading_level(style_name)
            if lvl is not None:
                plain = {"bold": False, "italic": False, "strikethrough": False, "underline": False}
                blocks.append(
                    Heading(level=lvl, runs=_inline_runs(elem, plain, resolver, None, footnotes))
                )
            else:
                blocks.append(Paragraph(runs=_paragraph_runs(elem, resolver, footnotes)))
    elif tag == _TEXT_H:
        # Headings are emphasised by the '#' marker, so do NOT also apply the
        # heading style's paragraph-level bold/italic (would give '# **x**').
        # Inline spans inside a heading still keep their own formatting.
        plain = {"bold": False, "italic": False, "strikethrough": False, "underline": False}
        blocks.append(
            Heading(
                level=resolver.heading_level(elem),
                runs=_inline_runs(elem, plain, resolver, None, footnotes),
            )
        )
    elif tag == _TEXT_LIST:
        _walk_list(elem, resolver, blocks, depth, footnotes)
    elif tag == _TABLE:
        blocks.append(_walk_table(elem, resolver, footnotes))
    elif tag == _TEXT_SECTION or _local(tag) in _BLOCK_LOCAL:
        _walk_into(elem, resolver, blocks, depth, footnotes)
    elif _local(tag) in _INDEX_CONTAINER_LOCALS:
        _walk_toc(elem, resolver, blocks, footnotes)
    elif tag == _TEXT_INDEX_TITLE:
        # Rendered TOC title: a text container (its text may sit directly
        # on the element or inside child <text:p> elements).
        base = resolver.char_format(elem.get(q("text", "style-name")))
        blocks.append(Paragraph(runs=_inline_runs(elem, base, resolver, None, footnotes)))
    elif tag == _TEXT_NOTE:
        # Block-level placement (a note between paragraphs): there is no
        # inline position for a reference marker — record the footnote so
        # its text still reaches the output.
        _collect_note(elem, resolver, footnotes)
    # else: ignorable (metadata, binary-data, unknown inline) — skip.


def _walk_toc(
    toc_elem: ET.Element,
    resolver: StyleResolver,
    blocks: list[Block],
    footnotes: list[Footnote],
) -> None:
    """Extract a rendered generated index (TOC / table / object / bibliography):
    its title and entry paragraphs.

    The ``*-source`` / ``*-template`` children define how entries are
    generated — extracting them would duplicate the title text, so only the
    rendered ``text:index-body`` / ``text:index-title`` children are walked.
    """
    for child in toc_elem:
        if child.tag == _TEXT_INDEX_BODY:
            _walk_into(child, resolver, blocks, 0, footnotes)
        elif child.tag == _TEXT_INDEX_TITLE:
            _process_block(child, resolver, blocks, 0, footnotes)


def _walk_into(
    container: ET.Element,
    resolver: StyleResolver,
    blocks: list[Block],
    depth: int,
    footnotes: list[Footnote],
) -> None:
    for child in container:
        _process_block(child, resolver, blocks, depth, footnotes)


def _walk_list(
    list_elem: ET.Element,
    resolver: StyleResolver,
    blocks: list[Block],
    depth: int,
    footnotes: list[Footnote],
) -> None:
    style_name = list_elem.get(q("text", "style-name"))
    ordered = resolver.list_is_ordered(style_name, depth + 1)
    for item in list_elem:
        if item.tag in (_TEXT_LIST_HEADER, _TEXT_LIST_FOOTER):
            # A list's intro/outro prose — content, not an item (150
            # list-headers in the corpus; LO wraps them in text:p).
            _walk_into(item, resolver, blocks, depth, footnotes)
            continue
        if item.tag != _TEXT_LIST_ITEM:
            continue
        for child in item:
            if child.tag == _TEXT_P:
                # Level comes from the paragraph style chain when it encodes
                # one (LibreOffice flattens nested lists into siblings); the
                # XML nesting depth is the floor and the fallback.
                lvl = resolver.list_level(child.get(q("text", "style-name")))
                level = max(depth, lvl - 1) if lvl is not None else depth
                item_ordered = ordered
                if style_name is None:
                    # Generators (LO HTML import) omit text:style-name on
                    # nested lists; the scheme then lives on the paragraph
                    # style's list-style-name — the same signal LO itself
                    # uses to number the items.
                    lsn = resolver.list_style_for_paragraph(child.get(q("text", "style-name")))
                    if lsn is not None:
                        item_ordered = resolver.list_is_ordered(lsn, level + 1)
                blocks.append(
                    ListItem(
                        level=level,
                        ordered=item_ordered,
                        runs=_paragraph_runs(child, resolver, footnotes),
                    )
                )
            elif child.tag == _TEXT_NOTE:
                _collect_note(child, resolver, footnotes)
            elif child.tag == _TEXT_LIST:
                _walk_list(child, resolver, blocks, depth + 1, footnotes)
            elif _local(child.tag) in _BLOCK_LOCAL:
                _process_block(child, resolver, blocks, depth, footnotes)


def _int_attr(elem: ET.Element, name: str, default: int, cap: int) -> int:
    raw = elem.get(name)
    if raw is None:
        return default
    try:
        return max(1, min(int(raw), cap))
    except ValueError:
        return default


def _iter_table_rows(table_elem: ET.Element) -> Iterator[ET.Element]:
    """Yield ``table:table-row`` children in document order, including rows
    wrapped in ``table:table-header-rows`` (ODF schema §9.1.7 — header blocks
    LO and TC tooling emit; 676 in the corpus, all carrying real content)."""
    for child in table_elem:
        if child.tag == _TABLE_ROW:
            yield child
        elif child.tag == _TABLE_HEADER_ROWS:
            for row in child:
                if row.tag == _TABLE_ROW:
                    yield row


def _walk_table(
    table_elem: ET.Element, resolver: StyleResolver, footnotes: list[Footnote]
) -> Table:
    rows: list[list[list[Block]]] = []
    # Budget counts repeat-expansion only (see _walk_sheet in spreadsheet.py):
    # literal cells are bounded by the part-size cap, expansion by _limits.py.
    expanded = 0
    for row in _iter_table_rows(table_elem):
        row_repeat = _int_attr(row, q("table", "number-rows-repeated"), 1, cap=1000)
        cells: list[list[Block]] = []
        for cell in row:
            if cell.tag not in (_TABLE_CELL, _COVERED_CELL):
                continue
            col_repeat = _int_attr(cell, q("table", "number-columns-repeated"), 1, cap=1000)
            covered = cell.tag == _COVERED_CELL
            content = [] if covered else _walk_blocks(cell, resolver, footnotes)
            # Budget the expansion beyond the literal cell only; repeats
            # collapse to 1 once it runs out — content kept, expansion stops.
            extra = min(col_repeat - 1, MAX_EXPANDED_CELLS - expanded)
            for _ in range(1 + extra):
                cells.append([] if covered else content)
            expanded += extra
        # Duplicate the row as often as the remaining budget allows.
        width = len(cells)
        if width:
            copies = min(row_repeat, 1 + max(0, MAX_EXPANDED_CELLS - expanded) // width)
        else:
            # Empty rows cost no cells; cap them by row count instead.
            copies = min(row_repeat, MAX_EXPANDED_CELLS - len(rows))
        for _ in range(max(0, copies)):
            rows.append(list(cells))
        expanded += width * max(0, copies - 1)
    return Table(rows=rows, header=None)


def _walk_blocks(
    container: ET.Element, resolver: StyleResolver, footnotes: list[Footnote]
) -> list[Block]:
    blocks: list[Block] = []
    _walk_into(container, resolver, blocks, 0, footnotes)
    return blocks


def _find_title_paragraph(body: ET.Element, resolver: StyleResolver) -> str | None:
    for el in body.iter():
        if el.tag == _TEXT_P and resolver.is_title_style(el.get(q("text", "style-name"))):
            txt = "".join(el.itertext()).strip()
            if txt:
                return txt
    return None


def extract_odt(
    content_root: ET.Element,
    resolver: StyleResolver,
    meta_root: ET.Element | None = None,
) -> Document:
    """Extract an ODT :class:`Document` from a parsed ``content.xml`` root.

    *resolver* must be built from ``content.xml`` **and** ``styles.xml`` (the
    caller does this). *meta_root* (parsed ``meta.xml``) supplies ``dc:title``.
    """
    blocks: list[Block] = []
    footnotes: list[Footnote] = []
    title: str | None = None
    body = content_root.find(_OFFICE_BODY)
    if body is not None:
        text = body.find(_OFFICE_TEXT)
        if text is not None:
            _walk_into(text, resolver, blocks, 0, footnotes)
        if meta_root is not None:
            # dc:title lives under office:meta, NOT as a direct child of the
            # document-meta root — a plain find() here never matched.
            dc_title = meta_root.find(f".//{q('dc', 'title')}")
            if dc_title is not None:
                dc_text = (dc_title.text or "").strip()
                if dc_text:
                    title = dc_text
        if title is None:
            title = _find_title_paragraph(body, resolver)
    return Document(kind="odt", title=title, blocks=blocks, footnotes=footnotes)
