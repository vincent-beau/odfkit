# ROADMAP

Deferred / future work for odfkit. Items here are deliberate non-goals for v1
(see `implementation_plan.md` §1/§8 and `agents.md` §9 — scope temptation goes
here, not into code).

## Testing & conformance

- [ ] **LibreOffice text oracle cross-check**: compare extracted text against
      `soffice --convert-to txt` on the fixture corpus. Round-trip/oracle
      testing per TDF's interoperability guidance; needs fuzzy matching (LO's
      txt export loses structure), so this is a coverage check, not equality.
- [ ] **Real-world corpus import**: vetted ODF files from the ODF TC test
      resources (github.com/oasis-tcs/odf-tc — e.g. `ROWS_COLUMNS_ROW_COLUMN.ods`
      for repeat semantics) and/or the LibreOffice QA corpus, with attribution
      per the OASIS repository licence.
- [ ] **Schema validation in CI**: `tests/validate_fixtures.sh` exists but is
      local-only (needs Java + a one-time jar download); wire it as an
      optional CI job.
- [ ] **ODF 1.4 awareness**: 1.4 is published but not yet implemented in
      LibreOffice; re-check the extractors against its schema when it lands.

## Extraction

- [ ] Nested-table rendering fidelity (currently flattened to cell text).
- [ ] Localized number/date formats (v1 emits raw `office:value`).
- [ ] ODP hardening against real-world decks (stretch goal, plan M4 — the
      extractor exists but is unvalidated against real presentations).
- [ ] Image/embedded-object placeholders (`![alt]`), change tracking,
      comments, footnotes/endnotes — plan §1 out-of-scope list.

## Robustness & performance

- [ ] Streaming/iterparse path if huge-file support is ever required (current:
      in-memory read with a 512 MiB per-part cap, `_zip.py`).
- [ ] Budget tuning: `MAX_EXPANDED_CELLS` (100k per table/sheet, `_limits.py`)
      is flat; per-document or caller-configurable budgets if legitimate
      oversized sheets appear in the wild.
- [ ] `lxml` accelerated parse path (same API) for large documents.