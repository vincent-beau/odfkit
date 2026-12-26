"""The block model: renderer-agnostic structured output of every extractor.

This is the single source of truth all renderers consume. Extractors produce
*only* these dataclasses — never Markdown strings.
Adding fields is fine; renaming/removing is a breaking change.

Inline content is modelled as a list of :class:`Run` (text + formatting flags)
so bold/italic/strikethrough/hyperlinks survive into the block model and the
*renderer* decides how to spell them (``**bold**`` in Markdown, bare text in
plain text). The ``.text`` property on each block gives the formatting-free
string for quick access and JSON/plain-text rendering.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, TypeAlias

__all__ = [
    "Run",
    "Paragraph",
    "Heading",
    "ListItem",
    "Table",
    "Block",
    "Sheet",
    "Slide",
    "Footnote",
    "Document",
]


@dataclass(frozen=True)
class Run:
    """A span of inline text carrying formatting flags.

    ``link`` is the hyperlink target (an href) when this run sits inside a
    ``<text:a>`` anchor, else ``None``.
    """

    text: str
    bold: bool = False
    italic: bool = False
    strikethrough: bool = False
    underline: bool = False
    link: str | None = None
    footnote: str | None = None


@dataclass
class Paragraph:
    """A block of inline runs (``<text:p>`` / ``<text:h>`` body)."""

    runs: list[Run] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class Heading:
    """A heading at *level* (1 = top). Runs carry the heading text."""

    level: int
    runs: list[Run] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class ListItem:
    """One list item at nesting *level* (0 = outermost).

    ``ordered`` distinguishes numbered lists from bullets. Nested lists are
    flattened into a single list of items with increasing ``level`` (the
    renderer indents by level), matching the plan's list model.
    """

    level: int
    ordered: bool
    runs: list[Run] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class Table:
    """A table. *rows* → cells → the blocks inside each cell.

    A cell is ``list[Block]`` so it can hold paragraphs *and* nested tables
    (ODF allows ``<table:table>`` inside a cell). For v1 the renderers flatten
    nested-table content to text inside the parent cell (Markdown has no native
    nested tables) — recorded as a known limitation.
    """

    rows: list[list[list[Block]]] = field(default_factory=list)
    header: bool | None = None  # True if first row is a header row (heuristic)


# Union of everything that can appear in a document body / cell. Defined after
# the classes; annotations above reference it lazily via ``from __future__``.
Block: TypeAlias = Paragraph | Heading | ListItem | Table


@dataclass
class Sheet:
    """One spreadsheet sheet (``<table:table>`` in an ``.ods``).

    Cell values are pre-rendered to strings (numbers/dates/percentages via the
    ``office:value`` / ``office:value-type`` dispatch); v1 emits raw values, not
    localized number formats.
    """

    name: str
    rows: list[list[str]] = field(default_factory=list)


@dataclass
class Slide:
    """One presentation slide (``<draw:page>`` in an ``.odp``).

    *body* carries the same block model as a document body: tables inside
    slides become :class:`Table` blocks, nested lists keep their levels, and
    run formatting survives. *title* and *notes* stay plain strings (title
    comes from frame heuristics, notes are joined prose).
    """

    index: int
    title: str | None = None
    body: list[Block] = field(default_factory=list)
    notes: str | None = None


@dataclass
class Footnote:
    """One footnote/endnote: its ``text:id`` plus the blocks of its body.

    Referenced in the flow by a :class:`Run` whose *footnote* holds the same
    id (empty text); separators (``text:note-class="separator"``) are never
    footnotes and are not recorded.
    """

    id: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Document:
    """The extraction result for one file.

    Exactly one of *blocks* / *sheets* / *slides* is populated for a given
    *kind*; the others stay empty. *footnotes* collects every footnote/endnote
    of the document, in reference order.
    """

    kind: Literal["odt", "ods", "odp"]
    title: str | None = None
    blocks: list[Block] = field(default_factory=list)
    sheets: list[Sheet] = field(default_factory=list)
    slides: list[Slide] = field(default_factory=list)
    footnotes: list[Footnote] = field(default_factory=list)
