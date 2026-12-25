# odfkit

Pure-Python extraction of structured text from OpenDocument Format (ODF) files
— `.odt` (text), `.ods` (spreadsheet), `.odp` (presentation) — into a
renderer-agnostic block model, plus Markdown / plain-text / JSON output.

**Zero runtime dependencies.** Core uses only the Python standard library
(`zipfile` + `xml.etree.ElementTree`).

> Alpha. The API and block model may change. See `implementation_plan.md` for
> the roadmap and `agents.md` for contribution rules.

## Why

`nextcloud-mcp-server` supports ODF only when a Collabora Online service is
configured; without it, ODF files are reported as unsupported. `odfkit` is a
native, in-process, dependency-free ODF text extractor that fills that gap (and
works standalone as a library or CLI).

## Install

```bash
pip install odfkit
```

## CLI

```bash
odfkit file.odt                 # → Markdown on stdout
odfkit file.odt -f text         # → plain text
odfkit file.odt -f json         # → block model as JSON
odfkit file.odt -o out.md       # → write to file
```

## Library

```python
from odfkit import extract

doc = extract("file.odt")        # path or bytes
print(doc.title)
for block in doc.blocks:
    print(block)
```

## Format support

| Format | Status | Notes |
|---|---|---|
| `.odt` | extraction | paragraphs, headings, lists, tables, inline formatting, links |
| `.ods` | extraction | sheets, cell values, formulas (cached), merged/repeated cells |
| `.odp` | stretch | slides, titles, notes (best-effort) |

See the support matrix and known limitations in the README (post-v1).

## License

MIT — see [LICENSE](LICENSE).