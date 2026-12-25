# odfkit

Pure-Python extraction of structured text from OpenDocument Format (ODF)
files (`.odt` / `.ods` / `.odp`) → block model → Markdown / plain text / JSON.

**Zero runtime dependencies** (stdlib only: `zipfile` + `xml.etree.ElementTree`),
deterministic and idempotent, fully typed (PEP 561 `py.typed`), Python 3.10+.

## Why

ODF is LibreOffice's native format and an ISO/IEC standard (26300), yet most
Python extraction stacks treat it as second class — e.g.
`cbcoutinho/nextcloud-mcp-server` supports ODF *only* when a Collabora Online
service is configured; without one (the default deployment) every
`.odt/.ods/.odp` is dead-lettered as `unsupported_type`. odfkit fills that gap
in-process: no LibreOffice, no network, no external service.

## Install

Not on PyPI yet — install from a checkout:

```bash
pip install .            # runtime (zero dependencies)
pip install -e ".[dev]"  # + pytest / ruff / mypy for development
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
| `.odt` | `odt` | ✅ | Headings (level detection), ordered/bullet lists incl. nesting, tables (merged cells counted, nested tables), bold/italic/strikethrough runs, hyperlinks, line breaks, tabs, sections, document title |
| `.ods` | `ods` | ✅ | All sheets, value-type dispatch (string/float/percentage/currency/date/time/boolean), cached formula results, merged (covered) cells, LibreOffice padding collapse, used-range trim |
| `.odp` | `odp` | ⚠️ best-effort | Slides, titles, body text, speaker-notes heuristic — unit-tested on synthetic decks, **unvalidated against real decks** (stretch goal) |

## Known limitations (v1)

- **Raw cell values**: ODS cells emit `office:value` etc., not localized
  number/currency/date formats. Formula cells report their *cached* result —
  formulas are never evaluated.
- **Nested tables** are flattened to text inside the parent cell (Markdown
  has no nested tables); the block model keeps them nested for JSON consumers.
- **Formatting**: bold/italic/strikethrough (via character-style inheritance)
  and hyperlinks survive; alignment, indentation, fonts, colors and other
  paragraph properties are not rendered.
- **Skipped**: images, embedded objects, charts, change tracking, comments,
  footnotes/endnotes (no placeholders in v1).
- **Resource bounds** (DoS guards): repeat-expansion is capped at 100 000
  cells per table/sheet (`odfkit/_limits.py`); parts are capped at 512 MiB
  decompressed (`odfkit/_zip.py`).
- **Collabora parity gap**: when Collabora *is* configured upstream, that
  path is strictly better (full native-reader fidelity + image captioning).
  odfkit is the no-Collabora fallback and must never shadow the Collabora
  processor (it registers below it, by design).

## Development

```bash
pip install -e ".[dev]"
pytest                                # 54 tests, ~0.2 s
ruff check odfkit/ tests/ && ruff format odfkit/ tests/
mypy                                  # strict, odfkit/ only
tests/make_fixtures.sh                # regenerate fixtures (needs soffice)
tests/validate_fixtures.sh            # schema-check fixtures via the TDF
                                      # ODF Validator (needs java; optional)
```

Golden fixtures are LibreOffice-generated from the source documents in
`tests/fixtures/source/` — regenerate via the script, never hand-edit.
See `agents.md` for operating rules and `implementation_plan.md` for the
build plan; deferred items live in `ROADMAP.md`.

## License

MIT — see [LICENSE](LICENSE).