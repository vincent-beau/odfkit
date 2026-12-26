# odfkit

[![PyPI version](https://img.shields.io/pypi/v/odfkit.svg)](https://pypi.org/project/odfkit/)

Pure-Python extraction of structured text from OpenDocument Format (ODF)
files (`.odt` / `.ods` / `.odp`) → block model → Markdown / plain text / JSON.

**Zero runtime dependencies** (stdlib only: `zipfile` + `xml.etree.ElementTree`),
deterministic and idempotent, fully typed (PEP 561 `py.typed`), Python 3.10+.

**What's new in 0.1.2**: footnote/endnote extraction (GFM `[^id]` references
with definitions at the document end), empty-text link handling corrected to
match LO — [full history](https://github.com/vincent-beau/odfkit/blob/master/CHANGELOG.md).

## Why

ODF is LibreOffice's native format and an ISO/IEC standard (26300), yet most
Python extraction stacks treat it as second class — readers either skip it or
expect a running office-suite service to be available. odfkit makes ODF
content directly reachable from Python with zero runtime dependencies (no
LibreOffice, no network, no external service), so `.odt`/`.ods`/`.odp` files
can feed LLM and document pipelines, search indexing, conversion tooling and
automation anywhere Python runs.

## Install

```bash
pip install odfkit       # zero runtime dependencies
```

For development, from a checkout:

```bash
pip install -e ".[dev]"  # + pytest / ruff / mypy
```

## Usage

Library:

```python
from odfkit import extract
from odfkit.render import to_markdown

doc = extract("report.odt")        # path, bytes, or BytesIO
print(doc.kind, doc.title)         # 'odt', 'Quarterly report'
print(to_markdown(doc))            # or to_text(doc) / to_json(doc)

for block in doc.blocks:           # renderer-agnostic block model
    ...                            # Heading / Paragraph / ListItem / Table
```

`extract()` raises `OdfError` — and only `OdfError` — for genuinely broken
containers (not a ZIP, missing/unparseable `content.xml`, absurd part size,
pathological nesting). Malformed *content* degrades gracefully: unknown
elements are skipped, hostile repeat-expansion is bounded, one bad optional
part never kills the document.

CLI:

```bash
odfkit report.odt                     # Markdown to stdout
odfkit data.ods -f json               # block model as JSON
odfkit slides.odp -f text -o out.txt  # plain text to a file
python -m odfkit report.odt           # same, without installing the script
```

Exit codes: `0` success, `2` broken/unreadable input (message on stderr).

## Format support

| Extension | Kind | Status | Notes |
|---|---|---|---|
| `.odt` | `odt` | ✅ | Headings (incl. HTML-import style chains), ordered/bullet lists incl. nesting (incl. unstyled nested lists), tables (merged cells counted, nested tables), rendered tables of content, tracked changes as the "accept all changes" view, bold/italic/strikethrough/underline runs, hyperlinks, footnotes/endnotes, line breaks, tabs, sections, document title |
| `.ods` | `ods` | ✅ | All sheets, value-type dispatch (string/float/percentage/currency/date/time/boolean), cached formula results, merged (covered) cells, LibreOffice padding collapse, used-range trim |
| `.odp` | `odp` | ⚠️ best-effort | Slides, titles, body text as blocks (tables, nested lists and run formatting survive), speaker notes (both LibreOffice shapes: inline `presentation:notes` sections and legacy notes pages); field placeholders (`<numéro>`) excluded; title detection heuristic. Validated against a real text-heavy LO-generated deck + ODF TC test decks |

## Real-world validation

The extractor is tested against **122 real files** (official ODF TC documents
— spec parts, committee drafts, tracked-changes variants, feature test files —
plus LibreOffice-converted HTML/DOCX/RTF/XLSX/CSV feature docs) and a
phase-2 corpus of **unseen generators** (a text-heavy python-pptx→ODP deck,
odfpy-written ODT/ODS, pandoc-written ODT, CJK/RTL/emoji torture doc, a
50k-row spreadsheet): zero unhandled exceptions, zero hangs (slowest 2.2 s),
a LibreOffice text-export oracle cross-check with every miss explained
(locale display formats, LO formula localization, revision markup — see
`tests/realworld/oracle.py`), and **34,000+ deterministic mutation-fuzz
cases** (campaign + per-change regression gates) with zero contract
violations. Reproduce with:

```bash
tests/realworld/make_corpus.sh   # download odf-tc + generate feature docs
tests/realworld/sweep.py         # no-crash / no-hang gate over the corpus
tests/realworld/oracle.py file.odt [...]   # LO text-export cross-check
tests/realworld/fuzz.py 3000 42  # mutation fuzz: OdfError-or-clean only
```

## Known limitations (v1)

- **Raw cell values**: ODS cells emit `office:value` etc., not localized
  number/currency/date formats. Formula cells report their *cached* result —
  formulas are never evaluated.
- **Tracked changes**: the "accept all changes" view — inserted text is
  kept, deleted text and change comments are dropped (the
  `text:tracked-changes` side table is never walked).
- **Headers/footers, footnotes/endnotes, images, embedded objects, charts**:
  not extracted (no placeholders in v1); TOC entries *are* extracted as plain
  paragraphs. Footnote *text* flows inline where the generator put it (pandoc
  appends it at document end). Embedded-object metadata (`svg:desc`
  descriptions) and comments are never extracted — they are not prose.
- **Templates** (`.ott`/`.ots`/`.otp`) extract like their document kinds
  (template mimetypes fall through to structural detection). **Flat ODF**
  (`.fodt`/`.fods`/`.fodp` — single-file XML) is not supported: a clear
  `OdfError` says to convert to the zipped form.
- **ODP slides** carry the full block model: tables inside slides become
  tables, nested lists keep their levels, and run formatting (bold/italic/
  links) survives. `Slide.title`/`Slide.notes` stay plain strings, and title
  detection is heuristic (frame class/style name).
- **Large tables**: the DoS budget counts repeat-expansion only — literal
  cells are bounded by the 512 MiB part-size cap, so genuine big sheets
  (50k rows verified) extract fully; repeat-bombs still degrade gracefully.
- **Nested tables** are flattened to text inside the parent cell (Markdown
  has no nested tables); the block model keeps them nested for JSON consumers.
- **Formatting**: bold/italic/strikethrough/underline (via character-style
  inheritance) and hyperlinks survive; alignment, indentation, fonts, colors
  and other paragraph properties are not rendered.
- **Resource bounds** (DoS guards): repeat-expansion is capped at 100 000
  cells per table/sheet (`odfkit/_limits.py`); parts are capped at 512 MiB
  decompressed (`odfkit/_zip.py`); XML entity declarations are refused
  before parsing (expansion-bomb protection), and attribute-driven
  repetition (`text:s` spaces, outline/list levels) is clamped
  (`odfkit/_limits.py`).

## Development

```bash
pip install -e ".[dev]"
pytest                                # 99 tests, ~2 s
ruff check odfkit/ tests/ contrib/ && ruff format odfkit/ tests/ contrib/
mypy                                  # strict, odfkit/ only
tests/make_fixtures.sh                # regenerate fixtures (needs soffice)
tests/validate_fixtures.sh            # schema-check fixtures via the TDF
                                      # ODF Validator (needs java; optional)
tests/realworld/make_corpus.sh        # real-world corpus (network + soffice)
```

Golden fixtures are LibreOffice-generated from the source documents in
`tests/fixtures/source/` — regenerate via the script, never hand-edit.
Deferred items live in `ROADMAP.md`.

## License

MIT — see [LICENSE](https://github.com/vincent-beau/odfkit/blob/master/LICENSE).