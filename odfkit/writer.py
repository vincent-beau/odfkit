"""ODT (``.odt``) text extractor: walks ``office:text`` into the block model.

Produces :class:`~odfkit._blocks.Paragraph` / :class:`Heading` / :class:`ListItem`
/ :class:`Table` blocks. Never emits Markdown — that is ``render.py``'s job
(``agents.md`` §2 rule 4). Degrades gracefully on unknown elements.

The caller (:func:`odfkit.extract`) builds a :class:`StyleResolver` from both
``content.xml`` and the optional ``styles.xml`` part and passes it in, so list
styles and named paragraph styles resolve regardless of which part they live in.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from ._blocks import Block, Document, Heading, ListItem, Paragraph, Run, Table
from ._limits import MAX_EXPANDED_CELLS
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
_TEXT_TOC = q("text", "table-of-content")
_TEXT_INDEX_BODY = q("text", "index-body")
_TEXT_INDEX_TITLE = q("text", "index-title")
_TABLE = q("table", "table")
_TABLE_ROW = q("table", "table-row")
_TABLE_CELL = q("table", "table-cell")
_COVERED_CELL = q("table", "covered-table-cell")
_OFFICE_BODY = q("office", "body")
_OFFICE_TEXT = q("office", "text")

# Local names treated as block-level when walking unknown nodes (recurse rather
# than drop). Kept small on purpose.
_BLOCK_LOCAL = frozenset({"p", "h", "list", "table", "section"})


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _inline_runs(
    elem: ET.Element, base: dict[str, bool], resolver: StyleResolver, link: str | None
) -> list[Run]:
    """Flatten an element's inline content into :class:`Run` spans.

    Captures ``.text`` *and* every child's ``.tail`` — dropping tails is the
    classic cause of vanished words (``agents.md`` §4). Resolves bold/italic/
    strike from character styles and hyperlinks from ``<text:a>``.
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
                    link=href,
                )
            )

    add(elem.text or "", base, link)
    for child in elem:
        tag = child.tag
        if tag == _TEXT_SPAN:
            fmt = resolver.char_format(child.get(q("text", "style-name")))
            runs.extend(_inline_runs(child, fmt, resolver, link))
        elif tag == _TEXT_A:
            href = child.get(q("xlink", "href"))
            runs.extend(_inline_runs(child, base, resolver, href or link))
        elif tag == _TEXT_S:  # <text:s> = one or more spaces
            count = child.get(q("text", "c"), "1")
            add(" " * (int(count) if count.isdigit() else 1), base, link)
        elif tag == _TEXT_TAB:
            add("\t", base, link)
        elif tag == _TEXT_LINE_BREAK:
            add("\n", base, link)
        elif tag == _TEXT_SECTION:
            runs.extend(_inline_runs(child, base, resolver, link))
        else:
            runs.extend(_inline_runs(child, base, resolver, link))  # never lose text
        add(child.tail or "", base, link)
    return runs


def _paragraph_runs(p_elem: ET.Element, resolver: StyleResolver) -> list[Run]:
    base = resolver.char_format(p_elem.get(q("text", "style-name")))
    return _inline_runs(p_elem, base, resolver, None)


def _process_block(
    elem: ET.Element, resolver: StyleResolver, blocks: list[Block], depth: int
) -> None:
    """Handle one block-level element, appending the resulting block(s)."""
    tag = elem.tag
    if tag == _TEXT_P:
        style_name = elem.get(q("text", "style-name"))
        if resolver.is_title_style(style_name):
            blocks.append(Heading(level=1, runs=_paragraph_runs(elem, resolver)))
        else:
            # A text:p can be a heading when its style chain is a heading
            # style (LO's HTML import writes <h1> this way). '#' marks the
            # heading, so like the text:h path the runs stay unformatted.
            lvl = resolver.paragraph_heading_level(style_name)
            if lvl is not None:
                plain = {"bold": False, "italic": False, "strikethrough": False}
                blocks.append(Heading(level=lvl, runs=_inline_runs(elem, plain, resolver, None)))
            else:
                blocks.append(Paragraph(runs=_paragraph_runs(elem, resolver)))
    elif tag == _TEXT_H:
        # Headings are emphasised by the '#' marker, so do NOT also apply the
        # heading style's paragraph-level bold/italic (would give '# **x**').
        # Inline spans inside a heading still keep their own formatting.
        plain = {"bold": False, "italic": False, "strikethrough": False}
        blocks.append(
            Heading(
                level=resolver.heading_level(elem), runs=_inline_runs(elem, plain, resolver, None)
            )
        )
    elif tag == _TEXT_LIST:
        _walk_list(elem, resolver, blocks, depth)
    elif tag == _TABLE:
        blocks.append(_walk_table(elem, resolver))
    elif tag == _TEXT_SECTION or _local(tag) in _BLOCK_LOCAL:
        _walk_into(elem, resolver, blocks, depth)
    elif tag == _TEXT_TOC:
        _walk_toc(elem, resolver, blocks)
    elif tag == _TEXT_INDEX_TITLE:
        # Rendered TOC title: a text container (its text may sit directly
        # on the element or inside child <text:p> elements).
        base = resolver.char_format(elem.get(q("text", "style-name")))
        blocks.append(Paragraph(runs=_inline_runs(elem, base, resolver, None)))
    # else: ignorable (metadata, binary-data, unknown inline) — skip.


def _walk_toc(toc_elem: ET.Element, resolver: StyleResolver, blocks: list[Block]) -> None:
    """Extract a rendered table of contents: its title and entry paragraphs.

    The ``*-source`` / ``*-template`` siblings define how entries are
    generated — extracting them would duplicate the title text, so only the
    rendered ``text:index-body`` / ``text:index-title`` children are walked.
    """
    for child in toc_elem:
        if child.tag == _TEXT_INDEX_BODY:
            _walk_into(child, resolver, blocks, 0)
        elif child.tag == _TEXT_INDEX_TITLE:
            _process_block(child, resolver, blocks, 0)


def _walk_into(
    container: ET.Element, resolver: StyleResolver, blocks: list[Block], depth: int
) -> None:
    for child in container:
        _process_block(child, resolver, blocks, depth)


def _walk_list(
    list_elem: ET.Element, resolver: StyleResolver, blocks: list[Block], depth: int
) -> None:
    style_name = list_elem.get(q("text", "style-name"))
    ordered = resolver.list_is_ordered(style_name, depth + 1)
    for item in list_elem:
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
                        level=level, ordered=item_ordered, runs=_paragraph_runs(child, resolver)
                    )
                )
            elif child.tag == _TEXT_LIST:
                _walk_list(child, resolver, blocks, depth + 1)
            elif _local(child.tag) in _BLOCK_LOCAL:
                _process_block(child, resolver, blocks, depth)


def _int_attr(elem: ET.Element, name: str, default: int, cap: int) -> int:
    raw = elem.get(name)
    if raw is None:
        return default
    try:
        return max(1, min(int(raw), cap))
    except ValueError:
        return default


def _walk_table(table_elem: ET.Element, resolver: StyleResolver) -> Table:
    rows: list[list[list[Block]]] = []
    # Budget counts repeat-expansion only (see _walk_sheet in spreadsheet.py):
    # literal cells are bounded by the part-size cap, expansion by _limits.py.
    expanded = 0
    for row in table_elem:
        if row.tag != _TABLE_ROW:
            continue
        row_repeat = _int_attr(row, q("table", "number-rows-repeated"), 1, cap=1000)
        cells: list[list[Block]] = []
        for cell in row:
            if cell.tag not in (_TABLE_CELL, _COVERED_CELL):
                continue
            col_repeat = _int_attr(cell, q("table", "number-columns-repeated"), 1, cap=1000)
            covered = cell.tag == _COVERED_CELL
            content = [] if covered else _walk_blocks(cell, resolver)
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


def _walk_blocks(container: ET.Element, resolver: StyleResolver) -> list[Block]:
    blocks: list[Block] = []
    _walk_into(container, resolver, blocks, 0)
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
    title: str | None = None
    body = content_root.find(_OFFICE_BODY)
    if body is not None:
        text = body.find(_OFFICE_TEXT)
        if text is not None:
            _walk_into(text, resolver, blocks, 0)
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
    return Document(kind="odt", title=title, blocks=blocks)
