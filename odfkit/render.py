"""Renderers: turn the block model into Markdown, plain text, or JSON.

This is the *only* module that produces formatted output strings — extractors
never do. Keeping rendering separate means the same
extraction can feed an LLM (Markdown), a diff/log (plain text), or a program
(JSON) without re-parsing.
"""

from __future__ import annotations

import dataclasses
import json

from ._blocks import Block, Document, Heading, ListItem, Paragraph, Run, Sheet, Slide, Table

__all__ = ["to_markdown", "to_text", "to_json"]


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------
def _merge_runs(runs: list[Run]) -> list[Run]:
    """Collapse adjacent runs sharing identical formatting.

    LibreOffice splits prose into many small spans, so two adjacent bold runs
    would render as ``**a****b**`` instead of ``**ab**``. Run boundaries carry
    no meaning, so merging is content-preserving. Only Markdown needs this:
    plain text concatenates run text, and JSON keeps the raw spans.
    """
    merged: list[Run] = []
    for r in runs:
        if merged:
            p = merged[-1]
            if (p.bold, p.italic, p.strikethrough, p.underline, p.link, p.footnote) == (
                r.bold,
                r.italic,
                r.strikethrough,
                r.underline,
                r.link,
                r.footnote,
            ):
                merged[-1] = Run(
                    text=p.text + r.text,
                    bold=p.bold,
                    italic=p.italic,
                    strikethrough=p.strikethrough,
                    underline=p.underline,
                    link=p.link,
                    footnote=p.footnote,
                )
                continue
        merged.append(r)
    return merged


def _runs_md(runs: list[Run]) -> str:
    out: list[str] = []
    for r in _merge_runs(runs):
        if r.footnote:
            # Reference marker, not prose: GFM footnote syntax at the
            # reference position; definitions are appended at document end.
            out.append(f"[^{r.footnote}]")
        t = r.text
        if not t:
            continue
        if r.strikethrough:
            t = f"~~{t}~~"
        if r.italic:
            t = f"*{t}*"
        if r.bold:
            t = f"**{t}**"
        if r.underline:
            t = f"<u>{t}</u>"  # no Markdown underline syntax; HTML tag renders everywhere
        if r.link:
            t = f"[{t}]({r.link})"
        out.append(t)
    return "".join(out)


def _table_plain(table: Table) -> str:
    """Flatten a table to plain text (used for nested tables inside a cell)."""
    parts: list[str] = []
    for row in table.rows:
        for cell in row:
            parts.append(_blocks_plain(cell))
    return " ".join(p for p in parts if p)


def _blocks_plain(blocks: list[Block]) -> str:
    parts: list[str] = []
    for b in blocks:
        if isinstance(b, Table):
            parts.append(_table_plain(b))
        elif isinstance(b, (Paragraph, Heading, ListItem)):
            parts.append(_runs_md(b.runs))
        else:  # pragma: no cover - defensive
            parts.append(str(b))
    return " ".join(p for p in parts if p)


def _cell_md(blocks: list[Block]) -> str:
    parts: list[str] = []
    for b in blocks:
        if isinstance(b, Table):
            parts.append(_table_plain(b))
        elif isinstance(b, (Paragraph, Heading, ListItem)):
            parts.append(_runs_md(b.runs))
        else:  # pragma: no cover - defensive
            parts.append(str(b))
    txt = "<br>".join(p for p in parts if p)
    txt = txt.replace("|", "\\|").replace("\n", "<br>").replace("\t", " ")
    return txt


def _table_md(table: Table) -> str:
    if not table.rows:
        return ""
    width = max(len(r) for r in table.rows)
    if width == 0:
        return ""
    lines: list[str] = []
    for ri, row in enumerate(table.rows):
        cells = [_cell_md(c) for c in row]
        cells += [""] * (width - len(cells))
        lines.append("| " + " | ".join(cells) + " |")
        if ri == 0:  # pipe tables require a header delimiter after row 0
            lines.append("| " + " | ".join(["---"] * width) + " |")
    return "\n".join(lines)


def _blocks_md(blocks: list[Block]) -> str:
    parts: list[tuple[str, bool]] = []  # (markdown, is_list_item)
    for b in blocks:
        if isinstance(b, Heading):
            t = "#" * max(1, b.level) + " " + _runs_md(b.runs)
            if t.strip():
                parts.append((t, False))
        elif isinstance(b, Paragraph):
            t = _runs_md(b.runs)
            if t.strip():
                parts.append((t, False))
        elif isinstance(b, ListItem):
            indent = "  " * b.level
            marker = "1. " if b.ordered else "- "
            t = _runs_md(b.runs)
            if t.strip():
                parts.append((f"{indent}{marker}{t}", True))
        elif isinstance(b, Table):
            t = _table_md(b)
            if t:
                parts.append((t, False))
    # Consecutive list items join with a single newline (stay one list);
    # everything else is separated by a blank line.
    result = ""
    prev_list = False
    for i, (text, is_list) in enumerate(parts):
        if i == 0:
            result = text
        elif is_list and prev_list:
            result += "\n" + text
        else:
            result += "\n\n" + text
        prev_list = is_list
    return result


def _sheet_to_table(sheet: Sheet) -> Table:
    """Adapt a plain-text :class:`Sheet` grid into a :class:`Table` of cells.

    Each ODS cell string becomes a one-block cell (``[Paragraph]``), matching the
    ``list[list[list[Block]]]`` shape ODT tables use, so the same table renderer
    handles both.
    """
    return Table(rows=[[[Paragraph(runs=[Run(c)])] for c in row] for row in sheet.rows])


def _sheet_md(sheet: Sheet) -> str:
    if not sheet.rows:
        return f"## {sheet.name}" if sheet.name else ""
    body = _table_md(_sheet_to_table(sheet))
    header = f"## {sheet.name}\n\n" if sheet.name else ""
    return header + body


def to_markdown(doc: Document) -> str:
    """Render a document as Markdown."""
    parts: list[str] = []
    if doc.kind == "odt":
        body = _blocks_md(doc.blocks)
        if body:
            parts.append(body)
    elif doc.kind == "ods":
        parts.extend(s for s in (_sheet_md(sh) for sh in doc.sheets) if s)
    elif doc.kind == "odp":
        parts.extend(_slide_md(s) for s in doc.slides)
    if doc.footnotes:
        defs: list[str] = []
        for fn in doc.footnotes:
            t = _blocks_plain(fn.blocks)
            if t:
                defs.append(f"[^{fn.id}]: {t}")
        if defs:
            parts.append("\n".join(defs))
    return "\n\n".join(p for p in parts if p)


def _slide_md(slide: Slide) -> str:
    parts: list[str] = []
    title = slide.title or f"Slide {slide.index + 1}"
    parts.append(f"## {title}")
    body = _blocks_md(slide.body)
    if body:
        parts.append(body)
    if slide.notes:
        parts.append(f"*Notes: {slide.notes}*")
    return "\n\n".join(parts)


# --------------------------------------------------------------------------
# Plain text
# --------------------------------------------------------------------------
def _runs_text(runs: list[Run]) -> str:
    return "".join(r.text for r in runs)


def _table_text(table: Table) -> str:
    if not table.rows:
        return ""
    lines: list[str] = []
    for row in table.rows:
        cells = [_flatten_cell_plain(c).replace("\t", " ").replace("\n", " ") for c in row]
        lines.append("\t".join(cells))
    return "\n".join(lines)


def _flatten_cell_plain(blocks: list[Block]) -> str:
    parts: list[str] = []
    for b in blocks:
        if isinstance(b, Table):
            parts.append(_table_text(b))
        elif isinstance(b, (Paragraph, Heading, ListItem)):
            parts.append(_runs_text(b.runs))
        else:  # pragma: no cover - defensive
            parts.append(str(b))
    return " ".join(p for p in parts if p)


def _blocks_text(blocks: list[Block]) -> str:
    out: list[str] = []
    for b in blocks:
        if isinstance(b, (Heading, Paragraph)):
            t = _runs_text(b.runs)
            if t.strip():
                out.append(t)
        elif isinstance(b, ListItem):
            indent = "  " * b.level
            marker = "1. " if b.ordered else "- "
            t = _runs_text(b.runs)
            if t.strip():
                out.append(f"{indent}{marker}{t}")
        elif isinstance(b, Table):
            t = _table_text(b)
            if t:
                out.append(t)
    return "\n".join(out)


def to_text(doc: Document) -> str:
    """Render a document as plain text (tables are tab-separated)."""
    parts: list[str] = []
    if doc.kind == "odt":
        body = _blocks_text(doc.blocks)
        if body:
            parts.append(body)
    elif doc.kind == "ods":
        for sh in doc.sheets:
            if sh.name:
                parts.append(f"# {sh.name}")
            if sh.rows:
                t = _table_text(_sheet_to_table(sh))
                if t:
                    parts.append(t)
    elif doc.kind == "odp":
        for s in doc.slides:
            title = s.title or f"Slide {s.index + 1}"
            parts.append(title)
            body = _blocks_text(s.body)
            if body:
                parts.append(body)
            if s.notes:
                parts.append(f"Notes: {s.notes}")
    if doc.footnotes:
        lines = ["Footnotes:"]
        for fn in doc.footnotes:
            t = " ".join(_blocks_text(fn.blocks).split())
            if t:
                lines.append(f"[{fn.id}] {t}")
        if len(lines) > 1:
            parts.append("\n".join(lines))
    return "\n\n".join(p for p in parts if p)


# --------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------
def to_json(doc: Document) -> str:
    """Serialize the block model to JSON (renderer-agnostic round-trip)."""
    return json.dumps(dataclasses.asdict(doc), ensure_ascii=False, indent=2)
