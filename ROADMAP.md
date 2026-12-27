# ROADMAP

Deferred / future work for odfkit. Items here are deliberate non-goals for v1
— scope temptation goes here, not into code.

## Testing & conformance

- [x] **LibreOffice text oracle cross-check** — done 2026-12:
      `tests/realworld/oracle.py` (soffice txt/csv export comparison,
      normalized) + `sweep.py` no-crash gate; campaigns over 122 real files
      (odf-tc official documents, LO-converted feature docs, phase-2
      unseen-generator corpus), every miss explained. Keep the harness
      running for upstream-facing changes.
- [x] **Mutation fuzzing** — done 2026-12: `tests/realworld/fuzz.py`
      (deterministic seeds; byte-level + re-muxed XML mutations).
      22k cases, 0 contract violations after fixing the 4 leak classes it
      found; pinned by `tests/test_robustness.py` boundary regressions.
- [x] **Real-world corpus import (ODF TC)** — done 2026-12:
      `tests/realworld/make_corpus.sh` downloads the odf-tc documents at
      runtime (never committed; provenance noted in the script). The
      LibreOffice QA bug-corpus remains an optional addition.
- [x] **Schema validation in CI** — done 2026-12: `fixtures` job in ci.yml
      (setup-java 21 + cached ODF Validator jar) runs `validate_fixtures.sh`
      on every push/PR; all fixtures conform in extended-conformance mode.
- [x] **ODF 1.4 file support** — works today, nothing to build: odfkit
      ignores the `office:version` attribute and unknown elements by design,
      so 1.4 files extract like any other. Verified 2026-12: 9 corpus files
      declare 1.4 (M365 already saves as 1.4) — all extract fine, none uses
      a new feature; the 1.4 additions (decorative flags, gutter/placement,
      backgrounds, cosmetic list-numbering, EASTERSUNDAY, colour filters,
      charts, MathML, tables-in-shapes) carry no text into odfkit's scope.
      Re-check trigger: when LibreOffice implements the features and real
      docs start using them (first candidate: tables inside shapes).

## Extraction

- [ ] Nested-table rendering fidelity (currently flattened to cell text).
- [ ] Localized number/date formats (v1 emits raw `office:value`). Real-file
      signal 2026-12: three French *Estimatif* ODS from the user's Nextcloud
      corpus (not the test corpus) missed 11 lines in total — dd/mm/yyyy
      dates and comma decimals rendered per LO's locale. Those files carry
      zero number styles, so the display comes from the locale default, not
      document data: a fix is a locale-policy decision, not extraction work.
      Impact is small — the content is already indexed canonically (ISO
      dates, dot decimals), so semantic search matches; only exact
      French-format keyword queries would miss. Campaign scale-up
      2026-12 (399-file real corpus): 21 distinct spreadsheets below
      100%, full (untruncated) miss classification = 2177 date- or
      decimal-shaped, zero other; coverage drop tracks decimal density
      (financial docs 61–78%, text-heavy 98.7%+). Stays deferred.
- [x] **Underline** formatting — done 2026-12: verified that LO's HTML and
      RTF imports write `style:text-underline-style="solid"` (the earlier
      `fo:text-underline` note was loose phrasing — that attribute appears
      in neither import's output). Resolves via character-style inheritance
      to `Run.underline`, rendered as `<u>…</u>` in Markdown. Direct
      `<text:u>` elements stay unstyled, like `<text:b>`/`<text:i>`.
- [ ] **Headers/footers** — currently skipped; the old conformance
      rationale ("LO's text export includes them, so oracle coverage
      lags") was disproven 2026-12: LO 26.8's txt export prints no
      header/footer text (verified on `3789 Header Footer First.odt`:
      10 stored strings, none in LO's export, none in odfkit's; oracle
      stays 100%). They live in `style:header`/`style:footer` inside
      master-page styles (styles.xml), so extraction means resolving the
      page→master-page mapping — build only on search-value signal
      (header text never reaches the index today), not conformance.
- [ ] **Change-tracking exposure**: v1 extracts the "accept all changes"
      view (insertions kept, deletions + comments dropped — pinned by test).
      Surfacing deletions/insertions as distinct blocks is a future option.
- [x] ODP hardening against **text-heavy** real decks — done 2026-12
      (phase 2): a python-pptx→LO→ODP deck (titles, nested bullets, table,
      text boxes, notes on every slide) validated the extractor and found
      the notes/field-placeholder bugs, now fixed + pinned. Remaining
      best-effort gaps became the item below.
- [x] **ODP slide fidelity** — done 2026-12: `Slide.body` is now
      `list[Block]` (the writer's block machinery runs inside slides'
      drawing containers): tables become `Table` blocks, nested lists keep
      their levels, `text:h` in slides is no longer dropped, and run
      formatting (bold/italic/links) survives. Title/notes remain strings;
      title detection stays heuristic (frame class/style name).
- [x] **Merge adjacent same-format runs** — done 2026-12: `_merge_runs` in
      `render.py` collapses runs sharing bold/italic/strikethrough/link before
      Markdown wrapping, so LO's fragmented spans render `**ab**` not
      `**a****b**`. Content-preserving; plain text and JSON keep raw spans.
- [ ] Preserve list number formats: LO styles number some lists with
      letters/Roman numerals ("A)", "i."); odfkit renders every ordered
      list as "1." (content identical — campaign finding on the formula
      spec doc's conformance lists). Sibling artifact, 399-file campaign:
      LO's txt export injects bullet glyphs mid-line after tab-indented
      labels; odfkit emits none (content identical). Test-side fix —
      oracle normalization now strips stray bullet glyphs; the 7
      affected files read 100%.
- [ ] Flat ODF support (`.fodt`/`.fods`/`.fodp` — single-file XML):
      currently a clear `OdfError`; real support needs single-file
      dispatch + automatic-styles wiring through `StyleResolver`.
- [ ] Image/embedded-object placeholders (`![alt]`), comments — plan §1
      out-of-scope list.
- [x] **Footnotes/endnotes** — done 2026-12: `<text:note>` records as
      `Document.footnotes` (id + body blocks), referenced in the flow by
      empty runs carrying the note id. Both placements work — inline inside
      a paragraph (body used to splice mid-sentence) and block-level between
      paragraphs (used to be dropped silently); separators are skipped and
      citation markers never leak. Markdown renders GFM `[^id]` + end
      definitions; plain text appends a `Footnotes:` section.
- [x] **Empty-text hyperlink targets** — resolved 2026-12 (revised): 0.1.1
      surfaced hrefs of empty/whitespace anchors, but re-verification against
      LO 26.8 (controlled probe + 122-file oracle re-run) showed LO does not
      print them — reverted; anchors render their own text again.

## Robustness & performance

- [ ] Streaming/iterparse path if huge-file support is ever required (current:
      in-memory read with a 512 MiB per-part cap, `_zip.py`).
- [ ] Budget tuning: `MAX_EXPANDED_CELLS` (100k per table/sheet, `_limits.py`)
      counts repeat-expansion only since the phase-2 campaign (literal cells
      are bounded by the part-size cap — a real 50k-row sheet proved the old
      flat counting truncated legitimate data). Remaining: per-document or
      caller-configurable budgets if expansion-heavy legitimate documents
      ever appear.
- [ ] `lxml` accelerated parse path (same API) for large documents.