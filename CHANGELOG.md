# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.2] - 2026-12-27

### Added

- **Footnote/endnote extraction**: `<text:note>` elements are recorded as
  `Document.footnotes` (a `Footnote` with id + body blocks) and referenced
  in the flow by empty runs carrying the note id. Inline notes no longer
  splice their body into the sentence, block-level notes between paragraphs
  are no longer dropped, and separators (`text:note-class="separator"`) are
  skipped. Markdown renders GFM `[^id]` references with definitions at the
  document end; plain text appends a `Footnotes:` section.

### Fixed

- **Empty-text link handling corrected (reverts a 0.1.1 change)**: 0.1.1
  surfaced the href of anchors with empty or whitespace-only visible text,
  on the belief that LO's text export prints the target. Re-verification
  against LO 26.8 — a controlled probe plus a 122-file oracle re-run —
  shows LO prints nothing for an empty anchor and the anchor's own text
  for a whitespace one; the URLs seen in December's LO exports were
  literal visible text elsewhere in the document. Surfacing is reverted:
  such anchors render their own text again. The old behavior split lines
  mid-prose on HTML-imported documents (e.g. `See also FIND#FIND,
  LEFTB#LEFTB`) and broke oracle matches.

## [0.1.1] - 2026-12-26

### Added

- **Underline formatting**: character styles carrying
  `style:text-underline-style` (what LibreOffice's HTML and RTF imports
  write — verified against both) resolve through style inheritance to
  `Run.underline` and render as `<u>…</u>` in Markdown, which has no native
  underline syntax. Direct `<text:u>` elements remain unstyled, like
  `<text:b>`/`<text:i>`.

### Changed

- **Markdown merges adjacent same-format runs**: LibreOffice splits prose into
  many small spans; the renderer now collapses runs sharing identical
  bold/italic/strikethrough/underline/link before wrapping, so fragmented
  input yields `**ab**` instead of `**a****b**`. Content-preserving — plain
  text and JSON keep the raw span structure.

### Fixed

- **Empty-text hyperlink targets are no longer lost**: an anchor whose visible
  text is empty (or whitespace-only) now surfaces its href as the run text, so
  the URL reaches Markdown and plain text instead of vanishing — matching LO's
  own text export (oracle-campaign finding).

## [0.1.0] - 2026-12-26

### Security

- **Hostile-input hardening** (campaign found by deliberate probes, not
  fuzzing — byte-level mutation cannot synthesize these shapes):
  - XML entity declarations (billion laughs) are refused before parsing:
    the stdlib expat substitutes internal entities, so a few hundred bytes
    could expand to gigabytes — the part-size cap cannot bound
    post-parse expansion. The refusing scan is encoding-aware (catches
    UTF-16-hidden DTDs) and stops at the first declaration. DOCTYPEs
    without entities still parse.
  - Unclamped attribute digits clamp via `_limits.clamp_int`:
    `text:s@text:c` space repetition (1 000/run), outline/heading levels
    and list levels (10 — the renderers repeat `"#"`/indent per level),
    `fo:font-weight` (1 000). The helper also survives digit strings
    above Python 3.11's 4 300-digit `int()` limit, which would otherwise
    leak `ValueError` past the `OdfError`-only contract.
  - Cost: one extra linear expat pass per XML part (50k-row sheet:
    1.5 s → 2.2 s, RSS unchanged).

### Changed

- **Slide bodies are structured** (block-model extension; closes the ROADMAP
  "ODP slide fidelity" item): `Slide.body` is now `list[Block]` instead of
  `list[str]`. Tables inside slides become `Table` blocks (Markdown pipe
  tables / tab-separated text), nested lists keep their `ListItem` levels,
  `text:h` inside slides is no longer dropped (the old strings-only walk
  iterated `text:p` only — a never-lose-text gap), and run formatting
  (bold/italic/links) survives inside slides. `Slide.title` / `Slide.notes`
  remain plain strings; title detection stays frame-heuristic. Pre-1.0
  breaking model change — no external consumers yet. The ODP walk delegates
  to the writer's block machinery, so slide tables inherit the repeat-expansion
  budget and slide text inherits the attribute clamps.

### Fixed

- **Slide comments no longer leak into body text**: the ODP walk could
  surface `office:annotation` bodies (comment author/date/text) as slide
  or notes text — it recursed through drawing containers into comment
  subtrees. The skip set now covers annotation ids on both ODP paths
  (structural slide walk + legacy notes pages); the ODT path already
  skipped them (inline + block level). Pre-existing in the old
  strings-only walk; found by self-review of the slide-fidelity change
  and pinned by a regression test.

### Added

- **Real-world validation harness** (`tests/realworld/`): corpus builder
  (official ODF TC documents + LibreOffice-converted feature docs),
  no-crash/no-hang sweep, a LibreOffice text-export oracle cross-check,
  and deterministic mutation fuzzing (`fuzz.py`, byte-level + re-muxed
  XML mutations). Campaign result: 122 real files (TC docs, LO feature
  docs, a text-heavy pptx→ODP deck, odfpy-/pandoc-written files, a
  CJK/RTL/emoji torture doc, a 50k-row sheet) with 0 failures and 0
  hangs; 22,000 fuzz cases with 0 contract violations. The campaign found
  and fixed: 4 ODT extraction bugs (phase 1), ODP notes/field-placeholder
  handling, repeat-budget truncation of legitimate big sheets, and 4
  corrupt-container exception leaks (all pinned by regression tests).
- **Integration adapter** (`contrib/odf_processor.py`): drop-in
  `DocumentProcessor` for nextcloud-mcp-server (registered below richer
  configured paths), simulated against a faithful stand-in of the upstream
  contract in `tests/test_integration_upstream.py`.
- **ODT extraction**: paragraphs, headings (outline-level → style-chain
  detection, including HTML-import `text:p`-as-heading), ordered/bullet
  lists with nesting (paragraph-style chain + `<text:list>` depth,
  including unstyled nested lists via `style:list-style-name`, and
  `list-header`/`list-footer` intro/outro prose), tables (merged/covered
  cells counted for width, nested tables kept in the block model, rows
  wrapped in `table:table-header-rows`), rendered generated indexes (TOC,
  table-of-tables, object lists, bibliography — `*-source`/`*-template`
  skipped), tracked changes as the "accept all changes" view,
  bold/italic/strikethrough runs via character-style inheritance,
  hyperlinks, line breaks, tabs, sections, document title
  (`dc:title` nested under `office:meta`, Title-paragraph fallback).
  Inline metadata is never extracted: `svg:desc`/`svg:title` object
  descriptions and `office:annotation` comments are skipped while real
  text-box content is kept.
- **ODS extraction**: all sheets, cell value-type dispatch (string/float/
  percentage/currency/date/time/boolean), cached formula results
  (`office:value`, never evaluated), merged (covered) cells, LibreOffice
  trailing-padding collapse, used-range trim.
- **ODP extraction** (best-effort): slides, titles, body text, speaker
  notes in both LibreOffice shapes (modern inline `presentation:notes`
  sections and legacy notes pages — never leaking into slide bodies);
  `<text:page-number>`/`<text:page-count>` field placeholders excluded;
  slide indices count slides (notes pages never create index gaps).
  Validated against a real text-heavy LO-generated deck + ODF TC decks.
- **Renderers**: Markdown (pipe tables with escaped cells, grouped lists,
  level-indented nesting), plain text (tab-separated tables), JSON
  (block-model round-trip via `dataclasses.asdict`).
- **CLI**: `odfkit FILE [-f md|text|json] [-o OUT]`; exit 0 / 2 (broken
  input → stderr message); covered in-process *and* via `python -m odfkit`
  subprocess tests. Templates (`.ott`/`.ots`/`.otp`) extract like their
  document kinds; flat ODF (`.fodt` & co.) raises a clear `OdfError`
  pointing at the zipped form.
- **DoS guards**: per-table/sheet cell budget for repeat-expansion
  (`odfkit/_limits.py`, realized threat: docling#5485) — the budget counts
  *expanded* cells only, so legitimate large files (50k rows verified) are
  never truncated; literal cells are bounded by the 512 MiB per-part
  decompressed cap instead. `RecursionError` → `OdfError` contract; every
  corrupt-container path (bad zip headers, corrupt deflate streams, corrupt
  central directories, broken XML encoding declarations) converts to
  `OdfError` — verified by the fuzz gate.
- **Test suite**: 86 tests — golden Markdown against LibreOffice-generated
  fixtures (schema-validated with the TDF ODF Validator via
  `tests/validate_fixtures.sh`), synthetic edge-case builders
  (`tests/_build.py`), ODP heuristic coverage (titles, both notes shapes,
  field placeholders, slide index continuity) plus slide-fidelity
  regressions (table blocks, nested-list levels, heading/link/bold
  survival), tracked-changes / TOC /
  index-family / list-header / header-rows / metadata-leak regressions
  found by real-world testing, repeat-bomb + large-literal-table
  regressions, container-boundary leak regressions, hostile-input
  regressions (entity bombs, clamped attribute digits), template +
  flat-ODF containers, CLI subprocess wiring, 1000-row perf smoke,
  broken/missing/unknown-part degradation, upstream-adapter integration
  simulation.
- **CI**: GitHub Actions, Python 3.10–3.14, ruff + mypy strict + pytest +
  zero-dependency check.