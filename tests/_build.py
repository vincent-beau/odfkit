"""Minimal synthetic ODF zip builders for tests that must not need LibreOffice.

Produces just enough of a valid ODF container (``mimetype`` + ``content.xml``,
plus optional ``styles.xml`` / ``meta.xml``) for :func:`odfkit.extract` to run.
Use the real fixtures in ``tests/fixtures/`` for golden tests; use these for
edge cases (hostile repeats, broken parts, unknown elements) where hand-built
XML is the point.
"""

from __future__ import annotations

import io
import zipfile

OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
STYLE = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
FO = "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
XLINK = "http://www.w3.org/1999/xlink"
DRAW = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
PRESENTATION = "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"
DC = "http://purl.org/dc/elements/1.1/"

_MIME = {
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "ott": "application/vnd.oasis.opendocument.text-template",
    "ots": "application/vnd.oasis.opendocument.spreadsheet-template",
    "otp": "application/vnd.oasis.opendocument.presentation-template",
}

_NSDECL = (
    f'xmlns:office="{OFFICE}" xmlns:text="{TEXT}" xmlns:table="{TABLE}" '
    f'xmlns:style="{STYLE}" xmlns:fo="{FO}" xmlns:xlink="{XLINK}"'
)


def odf_bytes(
    kind: str, content_xml: str, *, styles_xml: str | None = None, meta_xml: str | None = None
) -> bytes:
    """Build a minimal ODF container of *kind* as bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", _MIME[kind])
        zf.writestr("content.xml", content_xml)
        if styles_xml is not None:
            zf.writestr("styles.xml", styles_xml)
        if meta_xml is not None:
            zf.writestr("meta.xml", meta_xml)
    return buf.getvalue()


def meta_xml(title: str) -> str:
    """A spec-shaped ``meta.xml``: dc:title nested under ``office:meta``."""
    return (
        f'<office:document-meta xmlns:office="{OFFICE}" xmlns:dc="{DC}">'
        f"<office:meta><dc:title>{title}</dc:title></office:meta>"
        f"</office:document-meta>"
    )


def odt_xml(body_inner: str) -> str:
    """Wrap *body_inner* in a minimal ``office:text`` document."""
    return (
        f"<office:office {_NSDECL}><office:body>"
        f"<office:text>{body_inner}</office:text>"
        f"</office:body></office:office>"
    )


def ods_xml(sheets_inner: str) -> str:
    """Wrap *sheets_inner* (``table:table`` elements) in ``office:spreadsheet``."""
    return (
        f"<office:office {_NSDECL}><office:body>"
        f"<office:spreadsheet>{sheets_inner}</office:spreadsheet>"
        f"</office:body></office:office>"
    )


def odp_xml(pages_inner: str) -> str:
    """Wrap *pages_inner* (``draw:page`` elements) in ``office:presentation``."""
    nsdecl = _NSDECL + f' xmlns:draw="{DRAW}" xmlns:presentation="{PRESENTATION}"'
    return (
        f"<office:office {nsdecl}><office:body>"
        f"<office:presentation>{pages_inner}</office:presentation>"
        f"</office:body></office:office>"
    )
