"""Style resolution for ODF: name normalisation, character-format inheritance,
heading-level and list-type lookups.

ODF formatting lives in *named styles* that can inherit from a parent
(``style:parent-style-name``), and style names are mangled on disk (spaces become
``_20_``). Styles are split across ``content.xml`` (``office:automatic-styles``)
and — for LibreOffice output — a separate ``styles.xml`` part (``office:styles`` +
its own automatic styles). :class:`StyleResolver` merges both sources into one
name→element map so callers never care which part a style came from.

Only the properties v1 cares about are resolved: bold / italic / strikethrough
(character), outline level (headings), and list level type (ordered vs bullet).
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from ._limits import MAX_LIST_LEVEL, MAX_OUTLINE_LEVEL, clamp_int
from ._namespaces import q

__all__ = ["StyleResolver"]

# ODF mangles style names: each byte outside the "safe" set becomes ``_HH_``.
# Space (0x20) → ``_20_`` is the dominant case ("Heading 1" → "Heading_20_1").
# ``shortcut:`` decodes any ``_HH_`` hex pair; upgrade if a generator escapes
# something this mis-decodes.
_MANGLE_RE = re.compile(r"_([0-9A-Fa-f]{2})_")

# Heading style names across languages, for the regex fallback. Matched against
# the *normalised* (un-mangled) name.
_HEADING_RE = re.compile(
    r"^(?:heading|überschrift|überschrift|titre|en-tête|en-tete|titel|"
    r"cabeçalho|cabecera|intestazione|rubrica|headline| Overskrift|otsikko)\s*(\d+)",
    re.IGNORECASE,
)
_TITLE_NAMES = frozenset({"title", "titre", "überschrift 1"})

# List-item paragraph styles encode their nesting level in the name
# ("Numbering 2", "List 3"). LibreOffice flattens nested lists into sibling
# <text:list> elements when importing OOXML, so the (parent) style chain is
# the only level signal there. Matched against the normalised name; a few
# locales — anything else degrades to the XML nesting depth.
_LIST_LEVEL_RE = re.compile(
    r"^(?:numbering|list|numérotation|liste|numeración|nummering)\s*(\d+)$",
    re.IGNORECASE,
)


def _decode_name(name: str | None) -> str:
    """Reverse ODF style-name mangling (``Heading_20_1`` → ``Heading 1``)."""
    if not name:
        return ""
    return _MANGLE_RE.sub(lambda m: chr(int(m.group(1), 16)), name)


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _is_bold(value: str) -> bool:
    if value == "bold" or value == "bolder":
        return True
    n = clamp_int(value, 1_000)  # font weights above 1000 are nonsense; clamp kills digit bombs
    return n is not None and n >= 600


def _has_strike(line_style: str | None, line_type: str | None) -> bool:
    return any(v is not None and v != "none" for v in (line_style, line_type))


class StyleResolver:
    """Merges styles from one or more XML roots and answers format questions."""

    def __init__(self, *roots: ET.Element | None) -> None:
        self._styles: dict[str, ET.Element] = {}
        self._list_styles: dict[str, ET.Element] = {}
        for root in roots:
            if root is not None:
                self._collect(root)

    def _collect(self, root: ET.Element) -> None:
        for el in root.iter():
            tag = _local(el.tag)
            if tag == "style":
                name = el.get(q("style", "name"))
                if name:
                    self._styles.setdefault(name, el)
            elif tag == "list-style":
                name = el.get(q("style", "name"))
                if name:
                    self._list_styles.setdefault(name, el)

    # -- public helpers -------------------------------------------------

    def get_style(self, name: str | None) -> ET.Element | None:
        return self._styles.get(name) if name else None

    def normalize(self, name: str | None) -> str:
        return _decode_name(name)

    def char_format(self, style_name: str | None) -> dict[str, bool]:
        """Resolve bold/italic/strikethrough/underline for a character style.

        Follows the ``style:parent-style-name`` chain from root to leaf so a
        child inherits its parent's formatting unless it overrides it. Returns
        ``{"bold": bool, "italic": bool, "strikethrough": bool,
        "underline": bool}``.
        """
        result = {"bold": False, "italic": False, "strikethrough": False, "underline": False}
        if not style_name:
            return result
        chain: list[ET.Element] = []
        seen: set[str] = set()
        cur: str | None = style_name
        while cur and cur not in seen and cur in self._styles:
            seen.add(cur)
            st = self._styles[cur]
            chain.append(st)
            cur = st.get(q("style", "parent-style-name"))
        # Apply root→leaf so the leaf (most specific) overrides.
        for st in reversed(chain):
            tp = st.find(q("style", "text-properties"))
            if tp is None:
                continue
            fw = tp.get(q("fo", "font-weight"))
            if fw is not None:
                result["bold"] = _is_bold(fw)
            fs = tp.get(q("fo", "font-style"))
            if fs is not None:
                result["italic"] = fs == "italic"
            tls = tp.get(q("style", "text-line-through-style"))
            tlt = tp.get(q("style", "text-line-through-type"))
            if tls is not None or tlt is not None:
                result["strikethrough"] = _has_strike(tls, tlt)
            tus = tp.get(q("style", "text-underline-style"))
            if tus is not None:
                result["underline"] = tus != "none"
        return result

    def heading_level(self, h_elem: ET.Element) -> int:
        """Detect a heading's level from a ``<text:h>`` element.

        Order (do not invert): direct ``text:outline-level``
        attribute → the paragraph style's ``default-outline-level`` /
        ``paragraph-properties@text:outline-level`` → normalised style-name
        regex → default 1.
        """
        ol = h_elem.get(q("text", "outline-level"))
        n = clamp_int(ol, MAX_OUTLINE_LEVEL)
        if n is not None:
            return n
        style_name = h_elem.get(q("text", "style-name"))
        st = self.get_style(style_name)
        if st is not None:
            dol = st.get(q("style", "default-outline-level"))
            n = clamp_int(dol, MAX_OUTLINE_LEVEL)
            if n is not None:
                return n
            pp = st.find(q("style", "paragraph-properties"))
            if pp is not None:
                pol = pp.get(q("text", "outline-level"))
                n = clamp_int(pol, MAX_OUTLINE_LEVEL)
                if n is not None:
                    return n
        m = _HEADING_RE.match(self.normalize(style_name))
        if m:
            n = clamp_int(m.group(1), MAX_OUTLINE_LEVEL)
            return n if n is not None else 1
        return 1

    def is_title_style(self, style_name: str | None) -> bool:
        return self.normalize(style_name).strip().lower() in _TITLE_NAMES

    def paragraph_heading_level(self, style_name: str | None) -> int | None:
        """Heading level encoded in a paragraph style's chain, else ``None``.

        ``<text:p>`` elements can *be* headings when their style inherits from
        a heading style (LibreOffice's HTML import represents ``<h1>`` as a
        ``text:p`` whose parent is ``Heading_20_1``). Walks the
        ``style:parent-style-name`` chain leaf-first, checking outline-level
        attributes and the normalised name regex at each step — including
        styles the document references but never defines.
        """
        seen: set[str] = set()
        cur = style_name
        while cur and cur not in seen:
            seen.add(cur)
            st = self.get_style(cur)
            if st is not None:
                dol = st.get(q("style", "default-outline-level"))
                n = clamp_int(dol, MAX_OUTLINE_LEVEL)
                if n is not None:
                    return n
                pp = st.find(q("style", "paragraph-properties"))
                if pp is not None:
                    pol = pp.get(q("text", "outline-level"))
                    n = clamp_int(pol, MAX_OUTLINE_LEVEL)
                    if n is not None:
                        return n
            m = _HEADING_RE.match(self.normalize(cur))
            if m:
                n = clamp_int(m.group(1), MAX_OUTLINE_LEVEL)
                return n if n is not None else 1
            if st is None:
                return None  # undefined style: no parent to walk up to
            cur = st.get(q("style", "parent-style-name"))
        return None

    def list_style_for_paragraph(self, style_name: str | None) -> str | None:
        """The ``text:list-style`` a paragraph belongs to, via ``style:list-style-name``.

        Walks the parent-style chain. Returns ``None`` when the paragraph is
        not in a list. Needed because generators (LO's HTML import) emit
        nested ``<text:list>`` elements *without* ``text:style-name`` — the
        list scheme then lives only on the paragraph styles.
        """
        seen: set[str] = set()
        cur = style_name
        while cur and cur not in seen:
            seen.add(cur)
            st = self.get_style(cur)
            if st is None:
                return None
            lsn = st.get(q("style", "list-style-name"))
            if lsn:
                return lsn
            cur = st.get(q("style", "parent-style-name"))
        return None

    def list_level(self, style_name: str | None) -> int | None:
        """1-based nesting level encoded in a list paragraph style's name.

        Walks the ``style:parent-style-name`` chain looking for a level name
        ("Numbering 2" → 2). LibreOffice flattens nested lists into sibling
        ``<text:list>`` elements on OOXML import, so the style chain is the
        only level signal there. Returns ``None`` when nothing is encoded —
        callers fall back to the XML nesting depth.
        """
        seen: set[str] = set()
        cur = style_name
        while cur and cur not in seen:
            seen.add(cur)
            m = _LIST_LEVEL_RE.match(self.normalize(cur))
            if m:
                return clamp_int(m.group(1), MAX_LIST_LEVEL)
            st = self.get_style(cur)
            if st is None:
                return None
            cur = st.get(q("style", "parent-style-name"))
        return None

    def list_is_ordered(self, list_style_name: str | None, level: int) -> bool:
        """True if the list level uses numbers (ordered), False for bullets.

        *level* is 1-based nesting depth. Looks up the ``text:list-style`` by
        name and inspects the level element whose ``text:level`` matches:
        ``text:list-level-style-number`` → ordered, ``-bullet`` → bullets.
        Falls back to False (unordered) when the style/level is absent.
        """
        if not list_style_name:
            return False
        ls = self._list_styles.get(list_style_name)
        if ls is None:
            return False
        level_str = str(level)
        for child in ls:
            if child.get(q("text", "level")) == level_str:
                tag = _local(child.tag)
                if tag == "list-level-style-number":
                    return True
                if tag == "list-level-style-bullet":
                    return False
        return False
