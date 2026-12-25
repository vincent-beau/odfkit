# ROADMAP

Deferred / future work for odfkit. Items here are deliberate non-goals for v1
(see `implementation_plan.md` §1/§8 and `agents.md` §9 — scope temptation goes
here, not into code).

## Testing & conformance

- [x] **LibreOffice text oracle cross-check** — done 2026-12:
      `tests/realworld/oracle.py` (soffice txt/csv export comparison,
      normalized) + `sweep.py` no-crash gate; campaign over 116 real files
      (odf-tc official documents + LO-converted feature docs), every miss
      explained. Keep the harness running for upstream-facing changes.
- [x] **Real-world corpus import (ODF TC)** — done 2026-12:
      `tests/realworld/make_corpus.sh` downloads the odf-tc documents at
      runtime (never committed; provenance noted in the script). The
      LibreOffice QA bug-corpus remains an optional addition.
- [ ] **Schema validation in CI**: `tests/validate_fixtures.sh` exists but is
      local-only (needs Java + a one-time jar download); wire it as an
      optional CI job.
- [ ] **ODF 1.4 awareness**: 1.4 is published but not yet implemented in
      LibreOffice; re-check the extractors against its schema when it lands.

## Extraction

- [ ] Nested-table rendering fidelity (currently flattened to cell text).
- [ ] Localized number/date formats (v1 emits raw `office:value`).
- [ ] **Underline** formatting (campaign finding: RTF/HTML imports carry
      `fo:text-underline`; v1 renders bold/italic/strikethrough only).
- [ ] **Headers/footers** (`office:header`/`office:footer`) — currently
      skipped; LO's own text export includes them, so oracle coverage of
      header/footer-heavy docs will always lag.
- [ ] **Change-tracking exposure**: v1 extracts the "accept all changes"
      view (insertions kept, deletions + comments dropped — pinned by test).
      Surfacing deletions/insertions as distinct blocks is a future option.
- [ ] ODP hardening against **text-heavy** real decks (stretch goal, plan
      M4 — validated against ODF TC test decks, which are graphics-heavy;
      a text-heavy LibreOffice-generated deck is still unproven).
- [ ] Merge adjacent same-format runs (cosmetic: Markdown output shows
      `**a****b**` artifacts where LO emits many small formatted runs;
      content is correct, rendering is ugly).
- [ ] Image/embedded-object placeholders (`![alt]`), comments,
      footnotes/endnotes — plan §1 out-of-scope list.

## Robustness & performance

- [ ] Streaming/iterparse path if huge-file support is ever required (current:
      in-memory read with a 512 MiB per-part cap, `_zip.py`).
- [ ] Budget tuning: `MAX_EXPANDED_CELLS` (100k per table/sheet, `_limits.py`)
      is flat; per-document or caller-configurable budgets if legitimate
      oversized sheets appear in the wild.
- [ ] `lxml` accelerated parse path (same API) for large documents.