"""Robustness gates (agents.md §5): broken containers degrade or raise the one
documented exception (:class:`OdfError`) — never anything else, never a hang.

Synthetic hostile/malformed inputs are built with ``_build`` (no LibreOffice);
the corpus file is the committed ``tests/fixtures/corpus/random-bytes.odt``.
"""

import io
import time
from pathlib import Path

import pytest
from _build import odf_bytes, odt_xml

import odfkit._zip as _zip_mod
from odfkit import OdfError, extract
from odfkit._limits import MAX_EXPANDED_CELLS

FIXTURES = Path(__file__).parent / "fixtures"
CORPUS = FIXTURES / "corpus" / "random-bytes.odt"


def test_random_bytes_corpus_raises_only_odf_error() -> None:
    # agents.md §5.4: every extractor must survive the corpus file without an
    # unhandled exception — here: a clean OdfError, nothing else leaks.
    with pytest.raises(OdfError):
        extract(CORPUS)


def test_missing_content_xml() -> None:
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.text")
    with pytest.raises(OdfError, match="no content.xml"):
        extract(buf.getvalue())


def test_broken_content_xml_is_fatal() -> None:
    # content.xml unparseable → genuinely broken container → OdfError.
    with pytest.raises(OdfError, match="malformed XML"):
        extract(odf_bytes("odt", "<office:office><office:body>"))


def test_broken_optional_part_degrades() -> None:
    # A broken styles.xml must not kill the document (one bad part ≠ dead doc).
    data = odf_bytes("odt", odt_xml("<text:p>hello</text:p>"), styles_xml="<office:styles>broken")
    doc = extract(data)
    assert doc.blocks[0].text == "hello"  # type: ignore[attr-defined]


def test_unknown_elements_degrade() -> None:
    # Unknown block elements are skipped; unknown inline content is kept
    # ("never lose text" — writer.py recurses into unknown inlines).
    inner = (
        "<office:unknown>ignore me</office:unknown>"
        "<text:p>kept</text:p>"
        "<text:p>with <text:unknown-inline>drop</text:unknown-inline> tail</text:p>"
    )
    doc = extract(odf_bytes("odt", odt_xml(inner)))
    texts = [b.text for b in doc.blocks if hasattr(b, "text")]  # type: ignore[attr-defined]
    assert texts == ["kept", "with drop tail"]


@pytest.mark.parametrize("as_kind", ["path", "str", "bytes", "bytesio"])
def test_input_types(as_kind: str) -> None:
    data = (FIXTURES / "rich.odt").read_bytes()
    if as_kind == "path":
        doc = extract(FIXTURES / "rich.odt")
    elif as_kind == "str":
        doc = extract(str(FIXTURES / "rich.odt"))
    elif as_kind == "bytes":
        doc = extract(data)
    else:
        doc = extract(io.BytesIO(data))
    assert doc.title == "Title Here"
    assert doc.blocks  # every input form yields the same non-empty extraction


def test_odt_table_repeat_bomb_stays_bounded() -> None:
    # Same DoS shape as the ODS bomb, but through table:number-*-repeated in
    # an ODT table. Budget stops expansion; never hangs, never raises.
    bomb = (
        "<table:table>"
        '<table:table-row table:number-rows-repeated="1000000000">'
        '<table:table-cell table:number-columns-repeated="1000000000">'
        "<text:p>x</text:p>"
        "</table:table-cell>"
        "</table:table-row>"
        "</table:table>"
    )
    start = time.perf_counter()
    doc = extract(odf_bytes("odt", odt_xml(bomb)))
    elapsed = time.perf_counter() - start
    table = doc.blocks[0]
    cells = sum(len(row) for row in table.rows)
    assert cells <= MAX_EXPANDED_CELLS
    assert elapsed < 2.0


def test_deep_nesting_raises_odf_error_not_recursion() -> None:
    # Pathologically nested XML must surface as OdfError (the documented
    # exception), not RecursionError leaking out of the walker.
    xml = "<text:p>deep</text:p>"
    for _ in range(5000):
        xml = f"<text:section>{xml}</text:section>"
    with pytest.raises(OdfError, match="too deeply nested"):
        extract(odf_bytes("odt", odt_xml(xml)))


def test_part_size_cap_refuses(monkeypatch) -> None:
    # Zip-bomb guard: a part over the decompressed-size cap is refused with
    # OdfError (monkeypatched to a tiny cap so the test stays fast).
    monkeypatch.setattr(_zip_mod, "MAX_PART_UNCOMPRESSED", 100)
    big = odt_xml("<text:p>" + "x" * 500 + "</text:p>")
    with pytest.raises(OdfError, match="cap"):
        extract(odf_bytes("odt", big))
