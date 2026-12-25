"""ODF XML namespace constants and the qualified-name helper.

Every ODF element/attribute lives in a namespace. Hard-coding the URIs here
means the rest of the code never writes a raw ``{urn:...}tag`` string (see
``agents.md`` §4). Append new namespaces; never rename existing keys.
"""

from __future__ import annotations

# Namespace prefix → URI. Keys are the short names used by :func:`q`.
NS: dict[str, str] = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
    "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0",
    "dc": "http://purl.org/dc/elements/1.1/",
    "meta": "urn:oasis:names:tc:opendocument:xmlns:meta:1.0",
    "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
    "xlink": "http://www.w3.org/1999/xlink",
    "math": "http://www.w3.org/1998/Math/MathML",
    "anim": "urn:oasis:names:tc:opendocument:xmlns:animation:1.0",
    "chart": "urn:oasis:names:tc:opendocument:xmlns:chart:1.0",
    "xs": "http://www.w3.org/2001/XMLSchema",
}

# Reverse map: URI → prefix (handy for debugging / round-tripping).
PREFIX: dict[str, str] = {uri: prefix for prefix, uri in NS.items()}


def q(namespace: str, tag: str) -> str:
    """Return the Clark-notation qualified tag ``{uri}tag``.

    ``q("text", "p")`` → ``"{urn:oasis:names:tc:opendocument:xmlns:text:1.0}p"``.

    Raises:
        KeyError: if *namespace* is not a known prefix.
    """
    return f"{{{NS[namespace]}}}{tag}"


def attr(namespace: str, name: str) -> str:
    """Return a namespaced attribute name ``{uri}name`` (for ``attrib`` lookups)."""
    return f"{{{NS[namespace]}}}{name}"
