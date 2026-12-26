"""odfkit — pure-Python extraction of structured text from ODF files.

Public API::

    from odfkit import extract
    doc = extract("file.odt")        # or bytes
    doc.kind, doc.title, doc.blocks  # block model

``extract`` opens the ODF ZIP, parses ``content.xml`` (plus optional
``styles.xml`` / ``meta.xml``), detects the document kind, and dispatches to the
right extractor. It raises :class:`OdfError` — and only ``OdfError`` — for
genuinely broken containers; malformed *content* degrades gracefully instead.
"""

from __future__ import annotations

import zipfile
from xml.etree import ElementTree as ET

from ._blocks import Document, Footnote, Heading, ListItem, Paragraph, Run, Sheet, Slide, Table
from ._namespaces import q
from ._styles import StyleResolver
from ._zip import OdfError, Source, open_odf, parse_xml, read_part
from .spreadsheet import extract_ods
from .writer import extract_odt

__version__ = "0.1.2"

__all__ = [
    "extract",
    "OdfError",
    "Document",
    "Run",
    "Paragraph",
    "Heading",
    "ListItem",
    "Table",
    "Sheet",
    "Slide",
    "Footnote",
    "__version__",
]

_MIME_KIND = {
    "application/vnd.oasis.opendocument.text": "odt",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.oasis.opendocument.presentation": "odp",
}

_OFFICE_BODY = q("office", "body")
_OFFICE_SPREADSHEET = q("office", "spreadsheet")
_OFFICE_TEXT = q("office", "text")
_OFFICE_PRESENTATION = q("office", "presentation")
_DRAW_PAGE = q("draw", "page")


def _detect_kind(zf: zipfile.ZipFile, content_root: ET.Element) -> str:
    """Determine odt/ods/odp from the mimetype part, else from structure."""
    try:
        # Through read_part: a corrupt mimetype entry must degrade to the
        # structural fallback, not leak BadZipFile/zlib.error.
        data = read_part(zf, "mimetype")
        mime = data.decode("ascii", "replace").strip() if data else ""
    except OdfError:
        mime = ""
    kind = _MIME_KIND.get(mime)
    if kind:
        return kind
    # Structural fallback.
    body = content_root.find(_OFFICE_BODY)
    if body is not None:
        if body.find(_OFFICE_SPREADSHEET) is not None:
            return "ods"
        if body.find(_OFFICE_TEXT) is not None:
            return "odt"
        if body.find(_OFFICE_PRESENTATION) is not None:
            return "odp"
    if content_root.find(f".//{_DRAW_PAGE}") is not None:
        return "odp"
    raise OdfError("could not determine ODF document kind (unknown mimetype/structure)")


def _parse_optional(zf: zipfile.ZipFile, part: str) -> ET.Element | None:
    data = read_part(zf, part)
    if data is None:
        return None
    try:
        return parse_xml(data)
    except OdfError:
        # A broken optional part (meta.xml / styles.xml) must not kill the doc.
        return None


def extract(source: Source) -> Document:
    """Extract structured text from an ODF file.

    Args:
        source: a filesystem path (``str``/``Path``), ``bytes``, or ``BytesIO``.

    Returns:
        A :class:`~odfkit._blocks.Document` (block model). Render it with
        :func:`odfkit.render.to_markdown` / :func:`~odfkit.render.to_text` /
        :func:`~odfkit.render.to_json`.

    Raises:
        OdfError: if the input is not a valid ODF/ZIP container, ``content.xml``
            is missing or unparseable, or the kind cannot be determined.
    """
    try:
        with open_odf(source) as zf:
            content_data = read_part(zf, "content.xml")
            if content_data is None:
                raise OdfError("ODF container has no content.xml part")
            content_root = parse_xml(content_data)  # broken content.xml is fatal
            kind = _detect_kind(zf, content_root)
            styles_root = _parse_optional(zf, "styles.xml")
            resolver = StyleResolver(content_root, styles_root)

            if kind == "odt":
                meta_root = _parse_optional(zf, "meta.xml")
                return extract_odt(content_root, resolver, meta_root)
            if kind == "ods":
                return extract_ods(content_root)
            # odp
            from .presentation import extract_odp  # lazy: stretch goal

            return extract_odp(content_root, resolver)
    except RecursionError as exc:
        # Pathologically deep XML nesting can exhaust the parser/walker stack.
        # That is malformed input, not a bug — report it as the one exception
        # type extract() documents.
        raise OdfError("ODF document is too deeply nested to extract") from exc
