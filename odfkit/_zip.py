"""Safe access to the ODF ZIP container.

An ODF file is a ZIP archive. This module opens it from a path or bytes, reads
individual XML parts with a decompression-size guard (zip-bomb protection), and
parses XML with clean error handling.

Failure policy (``agents.md`` §2 rule 2): a *genuinely broken* container (not a
ZIP, missing/unparseable ``content.xml``, absurd part size) raises
:class:`OdfError` with a clear message. Malformed *optional* parts are the
caller's call to skip — see :func:`parse_xml`, which raises ``OdfError`` so the
extractor can catch it per-part and continue.
"""

from __future__ import annotations

import io
import xml.parsers.expat
import zipfile
from pathlib import Path
from typing import TypeAlias
from xml.etree import ElementTree as ET

__all__ = ["OdfError", "open_odf", "read_part", "parse_xml"]

# Refuse absurdly large decompressed parts (zip-bomb guard). Generous: a real
# content.xml can be tens of MB. ``shortcut:`` in-memory read, not streaming —
# upgrade to an iterparse/streaming path if huge-file support is ever required.
MAX_PART_UNCOMPRESSED = 512 * 1024 * 1024  # 512 MiB

_ChunkSize = 65536

Source: TypeAlias = str | Path | bytes | bytearray | io.BytesIO


class OdfError(Exception):
    """Raised for a genuinely broken ODF container, with a clear message.

    This is the *only* exception type :func:`odfkit.extract` is documented to
    raise for malformed input; callers (e.g. the MCP adapter) catch it to report
    degradation rather than crash.
    """


def _peek_head(source: Source) -> bytes:
    """First bytes of *source* (best effort), BOM stripped, lowercased —
    distinguishes flat XML from a corrupt ZIP. Failure path only, so a
    broken/unreadable source simply yields b""."""
    try:
        if isinstance(source, (bytes, bytearray)):
            head = bytes(source[:256])
        elif isinstance(source, io.BytesIO):
            snap = source.tell()
            source.seek(0)
            head = source.read(256)
            source.seek(snap)
        elif isinstance(source, (str, Path)):
            with open(source, "rb") as fh:
                head = fh.read(256)
        else:
            return b""
    except OSError:
        return b""
    head = head.lstrip()
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:].lstrip()
    return head.lower()


def open_odf(source: Source) -> zipfile.ZipFile:
    """Open an ODF file from a path or bytes; return the :class:`~zipfile.ZipFile`.

    The caller owns the ZipFile (use it as a context manager). Raises
    :class:`OdfError` if *source* is not a readable ZIP container.
    """
    try:
        if isinstance(source, (str, Path)):
            return zipfile.ZipFile(source)
        if isinstance(source, (bytes, bytearray)):
            return zipfile.ZipFile(io.BytesIO(bytes(source)))
        if isinstance(source, io.BytesIO):
            source.seek(0)
            return zipfile.ZipFile(source)
    except Exception as exc:  # noqa: BLE001 — trust boundary: besides
        # BadZipFile/OSError, a corrupt central directory leaks
        # UnicodeDecodeError/ValueError from zipfile internals (fuzz
        # campaign 2026-12); every container failure is an OdfError.
        head = _peek_head(source)
        if head.startswith(b"<?xml") or head.startswith(b"<office"):
            # Flat ODF is a real format — say so instead of claiming a
            # corrupt container.
            raise OdfError(
                "flat ODF (single-file XML, e.g. .fodt) is not supported — "
                "convert to a zipped .odt/.ods/.odp container"
            ) from exc
        raise OdfError(f"not a valid ODF/ZIP container: {exc}") from exc
    raise OdfError(f"unsupported source type: {type(source).__name__}")


def read_part(zf: zipfile.ZipFile, name: str) -> bytes | None:
    """Return the decompressed bytes of part *name*, or ``None`` if absent.

    Reads incrementally and aborts with :class:`OdfError` if the decompressed
    size exceeds :data:`MAX_PART_UNCOMPRESSED` (guards both a lying central
    directory and zip bombs).
    """
    try:
        info = zf.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_PART_UNCOMPRESSED:
        raise OdfError(
            f"part {name!r} decompresses to {info.file_size} bytes "
            f"(> {MAX_PART_UNCOMPRESSED} cap); refusing"
        )
    chunks: list[bytes] = []
    total = 0
    try:
        with zf.open(name) as fh:
            while chunk := fh.read(_ChunkSize):
                total += len(chunk)
                if total > MAX_PART_UNCOMPRESSED:
                    raise OdfError(
                        f"part {name!r} exceeded the {MAX_PART_UNCOMPRESSED}-byte cap "
                        "while decompressing; refusing"
                    )
                chunks.append(chunk)
    except OdfError:
        raise
    except Exception as exc:  # noqa: BLE001 — trust boundary: a corrupt local
        # header (BadZipFile) or deflate stream (zlib.error) is a broken
        # container, never a leak (fuzz campaign 2026-12).
        raise OdfError(f"part {name!r} could not be decompressed: {exc}") from exc
    return b"".join(chunks)


class _EntitiesDeclined(Exception):
    """Internal signal: the entity scan hit an entity declaration."""


def _scan_entity_declarations(data: bytes) -> None:
    """Refuse entity declarations before the real parse.

    A few hundred bytes of nested entities expand to gigabytes (billion
    laughs), and the part-size cap cannot bound expansion that happens
    inside the parser — the stdlib expat substitutes internal entities.
    ODF parts never legitimately declare entities. The scan is
    encoding-aware (expat decodes per the declaration, so UTF-16-hidden
    DTDs are caught) and stops at the first declaration, before any
    expansion. Malformed input is left to the real parse to report.
    """

    def _reject(*_args: object) -> None:
        raise _EntitiesDeclined

    parser = xml.parsers.expat.ParserCreate()
    parser.EntityDeclHandler = _reject
    parser.UnparsedEntityDeclHandler = _reject
    try:
        parser.Parse(data, True)
    except _EntitiesDeclined:
        raise OdfError(
            "ODF XML part declares entities — refusing to parse (entity-expansion protection)"
        ) from None
    except Exception:  # noqa: BLE001 — malformed: ET.fromstring reports it properly
        pass


def parse_xml(data: bytes) -> ET.Element:
    """Parse an ODF XML part into an :class:`~xml.etree.ElementTree.Element`.

    Raises :class:`OdfError` (wrapping ``ParseError``) on malformed XML so the
    caller can decide whether a bad part is fatal (``content.xml``) or skippable
    (``meta.xml``). Entity declarations are refused up front (see
    :func:`_scan_entity_declarations`); expat does not fetch external entities
    or DTD subsets, so no network access happens during parsing.
    """
    _scan_entity_declarations(data)
    try:
        return ET.fromstring(data)
    except Exception as exc:  # noqa: BLE001 — ParseError is the common case,
        # but a broken encoding declaration leaks LookupError from the codecs
        # layer, and deep nesting RecursionError (fuzz campaign 2026-12).
        raise OdfError(f"malformed XML: {exc}") from exc
