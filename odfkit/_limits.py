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

__all__ = ["MAX_EXPANDED_CELLS"]

# Maximum cells *created by repeat expansion*, per table (ODT) / per sheet
# (ODS). Generous for real documents (a 300×300 grid = 90 000 cells);
# anything past this is almost certainly hostile padding. Literal cells in
# the XML do not draw from this budget. ``shortcut:`` flat budget rather than
# streaming — revisit if expansion-heavy legitimate documents need support
# (ROADMAP: per-document / caller-configurable budgets).
MAX_EXPANDED_CELLS = 100_000
