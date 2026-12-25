# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **ODT extraction**: paragraphs, headings (outline-level → style-chain
  detection), ordered/bullet lists with nesting (paragraph-style chain +
  `<text:list>` depth), tables (merged/covered cells counted for width,
  nested tables kept in the block model), bold/italic/strikethrough runs via
  character-style inheritance, hyperlinks, line breaks, tabs, sections,
  document title from `meta.xml`.
- **ODS extraction**: all sheets, cell value-type dispatch (string/float/
  percentage/currency/date/time/boolean), cached formula results
  (`office:value`, never evaluated), merged (covered) cells, LibreOffice
  trailing-padding collapse, used-range trim.
- **ODP extraction** (best-effort): slides, titles, body text,
  speaker-notes heuristic; slide indices count slides (notes pages never
  create index gaps). Unit-tested on synthetic decks; still unvalidated
  against real LibreOffice-generated decks.
- **Renderers**: Markdown (pipe tables with escaped cells, grouped lists,
  level-indented nesting), plain text (tab-separated tables), JSON
  (block-model round-trip via `dataclasses.asdict`).
- **CLI**: `odfkit FILE [-f md|text|json] [-o OUT]`; exit 0 / 2 (broken
  input → stderr message).
- **DoS guards**: per-table/sheet cell budget for repeat-expansion
  (`odfkit/_limits.py`, realized threat: docling#5485), 512 MiB per-part
  decompressed cap, `RecursionError` → `OdfError` contract.
- **Test suite**: 54 tests — golden Markdown against LibreOffice-generated
  fixtures (schema-validated with the TDF ODF Validator via
  `tests/validate_fixtures.sh`), synthetic edge-case builders
  (`tests/_build.py`), ODP heuristic coverage (titles, notes pages, slide
  index continuity), repeat-bomb regression, 1000-row perf smoke,
  broken/missing/unknown-part degradation, CLI exit codes.
- **CI**: GitHub Actions, Python 3.10–3.13, ruff + mypy strict + pytest +
  zero-dependency check.