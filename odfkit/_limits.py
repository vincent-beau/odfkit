"""Resource limits for hostile or malformed input (DoS guards).

A few hundred bytes of ODF can ask for astronomical expansion: one cell with
``table:number-columns-repeated="1000000000"``, or a row with
``table:number-rows-repeated="1000000000"``. Expanding that literally hangs
or exhausts memory — an 833-byte ODS of this shape took down docling's ODS
reader (docling#5485 and friends). Every repeat-expansion point therefore
draws from a per-table (ODT) / per-sheet (ODS) cell budget: when the budget
runs out, expansion stops and whatever fit is kept — graceful degradation
(``agents.md`` §2 rule 2), never an exception, never a hang.
"""

from __future__ import annotations

__all__ = ["MAX_EXPANDED_CELLS"]

# Maximum cells materialised by repeat-expansion, per table (ODT) or per
# sheet (ODS). Generous for real documents (a 300×300 grid = 90 000 cells);
# anything past this is almost certainly hostile padding. ``shortcut:`` flat
# budget rather than streaming — revisit if legitimate oversized sheets ever
# need support (ROADMAP: per-document / caller-configurable budgets).
MAX_EXPANDED_CELLS = 100_000
