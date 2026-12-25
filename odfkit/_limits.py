"""Resource limits for hostile or malformed input (DoS guards).

A few hundred bytes of ODF can ask for astronomical expansion: one cell with
``table:number-columns-repeated="1000000000"``, or a row with
``table:number-rows-repeated="1000000000"``. Expanding that literally hangs
or exhausts memory — an 833-byte ODS of this shape took down docling's ODS
reader (docling#5485 and friends). The budget therefore counts only cells
*created by repeat expansion* (the unbounded vector): when it runs out,
expansion collapses and whatever literal content the file actually holds is
kept — graceful degradation (``agents.md`` §2 rule 2), never an exception,
never a hang. Literal XML cells are bounded by the part-size cap in ``_zip``
instead, so legitimate large files are never truncated (a real-world 50k-row
sheet hit the old flat budget — 2026-12 campaign).
"""

from __future__ import annotations

__all__ = [
    "MAX_EXPANDED_CELLS",
    "MAX_TEXT_SPACES",
    "MAX_OUTLINE_LEVEL",
    "MAX_LIST_LEVEL",
    "clamp_int",
]

# Maximum cells *created by repeat expansion*, per table (ODT) / per sheet
# (ODS). Generous for real documents (a 300×300 grid = 90 000 cells);
# anything past this is almost certainly hostile padding. Literal cells in
# the XML do not draw from this budget. ``shortcut:`` flat budget rather than
# streaming — revisit if expansion-heavy legitimate documents need support
# (ROADMAP: per-document / caller-configurable budgets).
MAX_EXPANDED_CELLS = 100_000

# Per-run cap for ``<text:s text:c="...">`` space repetition. The corpus max
# is 10; 1 000 leaves 100x headroom and keeps attribute-driven amplification
# proportional to the part size — unclamped, a 1 MB file of
# ``<text:s text:c="999999999"/>`` elements asks for gigabytes of spaces
# (expansion vector, 2026-12 hardening campaign).
MAX_TEXT_SPACES = 1_000

# Cap for outline/heading levels. LibreOffice heading styles go up to 10; the
# Markdown renderer repeats "#" per level, so an unclamped
# ``text:outline-level="999999999"`` turns one attribute into a gigabyte
# string (same campaign).
MAX_OUTLINE_LEVEL = 10

# Same story for list nesting: the renderer indents by level ("  " * level),
# and the level comes from style names ("Numbering 3") whose digit part is
# unbounded. 10 levels of indentation is already unusable.
MAX_LIST_LEVEL = 10


def clamp_int(raw: str | None, cap: int) -> int | None:
    """Parse *raw* as a non-negative int clamped to *cap*; ``None`` if absent
    or not a number.

    Digit strings longer than *cap* clamp without a full ``int()`` conversion:
    Python 3.11+ raises ``ValueError`` on strings above 4 300 digits, which
    would otherwise leak out of attribute parsing on hostile input.
    """
    if not raw:
        return None
    digits = raw.lstrip("0") or "0"
    if not digits.isdigit():
        return None
    if len(digits) > len(str(cap)):
        return cap
    n = int(digits)
    return n if n <= cap else cap
