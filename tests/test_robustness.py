"""Robustness gates (agents.md §5): broken containers degrade or raise the one
documented exception (:class:`OdfError`) — never anything else, never a hang.

Synthetic hostile/malformed inputs are built with ``_build`` (no LibreOffice);
the corpus file is the committed ``tests/fixtures/corpus/random-bytes.odt``.
"""

import io
import time
from pathlib import Path

import pytest
from _build import odf_bytes, odp_xml, ods_xml, odt_xml

import odfkit._zip as _zip_mod
from odfkit import OdfError, extract
from odfkit._limits import MAX_EXPANDED_CELLS, MAX_LIST_LEVEL, MAX_OUTLINE_LEVEL, MAX_TEXT_SPACES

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


def test_broken_encoding_declaration_is_odf_error() -> None:
    # Fuzz finding (2026-12): a corrupt `encoding` in the XML declaration
    # leaks LookupError from the codecs layer through expat — parse_xml must
    # wrap it as OdfError.
    xml = '<?xml version="1.0" encoding="bogus-8"?>' + odt_xml("<text:p>hi</text:p>")
    with pytest.raises(OdfError, match="malformed XML"):
        extract(odf_bytes("odt", xml))


def test_corrupt_local_header_is_odf_error() -> None:
    # Fuzz finding: zf.open() on a corrupt local file header raises
    # BadZipFile — read_part must wrap it as OdfError.
    data = bytearray(odf_bytes("odt", odt_xml("<text:p>hi</text:p>")))
    i = data.find(b"content.xml")  # local-header name copy comes first
    assert i > 30
    data[i - 30] = ord("X")  # break the "PK\x03\x04" local-header signature
    with pytest.raises(OdfError, match="could not be decompressed"):
        extract(bytes(data))


def test_corrupt_central_directory_utf8_is_odf_error() -> None:
    # Fuzz finding: a corrupt central-directory entry with the UTF-8 flag
    # set leaks UnicodeDecodeError from zipfile internals during ZipFile()
    # construction — open_odf must wrap it as OdfError.
    data = bytearray(odf_bytes("odt", odt_xml("<text:p>hi</text:p>")))
    cd = data.find(b"PK\x01\x02")
    assert cd >= 0
    flags = int.from_bytes(data[cd + 8 : cd + 10], "little") | 0x800  # UTF-8 flag
    data[cd + 8 : cd + 10] = flags.to_bytes(2, "little")
    namelen = int.from_bytes(data[cd + 28 : cd + 30], "little")
    data[cd + 46 : cd + 46 + namelen] = b"\xff" * namelen  # invalid UTF-8 name
    with pytest.raises(OdfError, match="not a valid ODF/ZIP container"):
        extract(bytes(data))


def test_template_containers_extract_via_structural_fallback() -> None:
    # Templates carry *-template mimetypes absent from _MIME_KIND — the
    # structural fallback must still detect the kind (verified against real
    # LO .ott/.ots/.otp exports in the 2026-12 campaign).
    doc = extract(odf_bytes("ott", odt_xml("<text:p>template body</text:p>")))
    assert doc.kind == "odt"
    assert doc.blocks[0].text == "template body"  # type: ignore[attr-defined]
    assert extract(odf_bytes("ots", ods_xml('<table:table table:name="S"/>'))).kind == "ods"
    assert extract(odf_bytes("otp", odp_xml(""))).kind == "odp"


def test_flat_odf_gets_clear_error(tmp_path: Path) -> None:
    # Flat ODF (.fodt/.fods/.fodp — single-file XML, no ZIP) is a real
    # format odfkit does not support: the error must say so, not claim a
    # corrupt container. Built from a real fixture's content.xml.
    import zipfile

    with zipfile.ZipFile(FIXTURES / "rich.odt") as zf:
        content = zf.read("content.xml")
    for source in (content, io.BytesIO(content)):
        with pytest.raises(OdfError, match="flat ODF"):
            extract(source)
    flat_file = tmp_path / "doc.fodt"
    flat_file.write_bytes(content)
    with pytest.raises(OdfError, match="flat ODF"):
        extract(flat_file)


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


def test_odt_large_literal_table_not_truncated() -> None:
    # Writer-side twin of test_large_literal_sheet_not_truncated: the budget
    # counts repeat expansion only, so a genuine big table is never truncated.
    n_rows = 17_000  # × 6 cells = 102k literal cells > MAX_EXPANDED_CELLS
    rows = "".join(
        "<table:table-row>"
        + "<table:table-cell><text:p>v</text:p></table:table-cell>" * 6
        + "</table:table-row>"
        for _ in range(n_rows)
    )
    doc = extract(odf_bytes("odt", odt_xml(f"<table:table>{rows}</table:table>")))
    table = doc.blocks[0]
    assert len(table.rows) == n_rows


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


def test_entity_expansion_bomb_rejected() -> None:
    # Billion laughs: a few hundred bytes of nested entities expand past
    # 10^6 characters — the part-size cap cannot bound expansion that
    # happens inside the parser. ODF parts never legitimately declare
    # entities, so the declaration itself is refused (2026-12 hardening).
    bomb = (
        '<!DOCTYPE r [<!ENTITY a "xxxxxxxxxx">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">'
        '<!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;">'
        "]>" + odt_xml("<text:p>&d;</text:p>")
    )
    with pytest.raises(OdfError, match="entit"):
        extract(odf_bytes("odt", bomb))


def test_doctype_without_entities_still_parses() -> None:
    # The scan refuses entity declarations, not DOCTYPEs in general — a
    # declaration without entities is harmless and must not false-positive.
    content = "<!DOCTYPE office:office>" + odt_xml("<text:p>still ok</text:p>")
    doc = extract(odf_bytes("odt", content))
    assert doc.blocks[0].text == "still ok"  # type: ignore[attr-defined]


def test_text_space_repetition_clamped() -> None:
    # text:c is an expansion vector (unclamped, a 1 MB file of <text:s>
    # elements asks for gigabytes of spaces), and digit strings above
    # Python's 4300-digit int() limit would leak ValueError. Both clamp.
    content = odt_xml(
        '<text:p>a<text:s text:c="999999999"/>b</text:p>'
        f'<text:p><text:s text:c="{"9" * 5000}"/>z</text:p>'
    )
    doc = extract(odf_bytes("odt", content))
    assert doc.blocks[0].text == "a" + " " * MAX_TEXT_SPACES + "b"  # type: ignore[attr-defined]
    assert doc.blocks[1].text == " " * MAX_TEXT_SPACES + "z"  # type: ignore[attr-defined]


def test_huge_outline_and_list_levels_clamped() -> None:
    # outline-level drives "#" * level in the Markdown renderer and list
    # levels drive the indent; style-name digits are unbounded too
    # ("Heading_20_" + 5000 nines must clamp, not raise).
    from odfkit._blocks import Heading, ListItem

    content = odt_xml(
        '<text:h text:outline-level="999999999">Big</text:h>'
        f'<text:h text:style-name="Heading_20_{"9" * 5000}">Also</text:h>'
        "<text:list><text:list-item>"
        f'<text:p text:style-name="Numbering_20_{"9" * 5000}">item</text:p>'
        "</text:list-item></text:list>"
    )
    doc = extract(odf_bytes("odt", content))
    headings = [b for b in doc.blocks if isinstance(b, Heading)]
    assert [h.level for h in headings] == [MAX_OUTLINE_LEVEL, MAX_OUTLINE_LEVEL]
    items = [b for b in doc.blocks if isinstance(b, ListItem)]
    assert items and items[0].level <= MAX_LIST_LEVEL


def test_huge_font_weight_clamps_not_raises() -> None:
    # fo:font-weight feeds bold detection; a 5000-digit value would leak
    # ValueError (Python 3.11+ digit limit) without clamping.
    styles = (
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
        'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0">'
        '<office:styles><style:style style:name="T1" style:family="text">'
        f'<style:text-properties fo:font-weight="{"9" * 5000}"/>'
        "</style:style></office:styles></office:document-styles>"
    )
    content = odt_xml('<text:p>t <text:span text:style-name="T1">x</text:span></text:p>')
    doc = extract(odf_bytes("odt", content, styles_xml=styles))
    para = doc.blocks[0]
    assert para.runs[-1].bold is True  # type: ignore[attr-defined]
