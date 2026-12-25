"""ODF fallback processor for nextcloud-mcp-server — contribution artifact.

Drop-in for ``nextcloud_mcp_server/document_processors/`` (e.g. as ``odf.py``),
registered like this::

    _registry.register(OdfProcessor(), priority=12)

Why priority 12: native readers (docx/xlsx/pptx), TextProcessor and
CollaboraProcessor all sit at 15 — with Collabora configured (ADR-039) it
keeps winning ODF, so odfkit can never shadow it; Unstructured sits at 10
and claims ``.odt`` with flattened structure, so odfkit (block-model
Markdown) beats it for all three ODF types. Without a Collabora URL the
registry currently has *no* processor for ``.odt/.ods/.odp`` at all
("an absent service means 'no processor for this type'", _builtin.py) —
this fills exactly that gap.

Requires ``pip install odfkit`` (pure-Python, zero runtime dependencies) and
``anyio`` (already an upstream dependency).

Semantics notes for reviewers:
- Text is the odfkit Markdown rendering of the block model (headings, lists,
  tables, formatting runs) — same ``parse_mode: markdown`` convention as the
  OOXML readers.
- Tracked changes are extracted as the "accept all changes" view: inserted
  text kept, deleted text and change comments dropped (the side-table
  ``text:tracked-changes`` part is never walked).
- Parsing is CPU-bound and offloaded with ``run_sync`` like the native
  readers; ``odfkit.extract`` only raises ``OdfError`` for genuinely broken
  containers, which becomes a ``ProcessorError`` here.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from anyio.to_thread import run_sync

from .base import DocumentProcessor, ProcessingResult, ProcessorError

logger = logging.getLogger(__name__)

ODT_MIME = "application/vnd.oasis.opendocument.text"
ODS_MIME = "application/vnd.oasis.opendocument.spreadsheet"
ODP_MIME = "application/vnd.oasis.opendocument.presentation"


class OdfProcessor(DocumentProcessor):
    """Extract ODF (``.odt``/``.ods``/``.odp``) as Markdown via odfkit.

    In-process: no LibreOffice binary, no Collabora service, no network.
    """

    @property
    def name(self) -> str:
        return "odfkit"

    @property
    def tier(self) -> str:
        return "fast"

    @property
    def supported_mime_types(self) -> set[str]:
        return {ODT_MIME, ODS_MIME, ODP_MIME}

    async def process(
        self,
        content: bytes,
        content_type: str,
        filename: str | None = None,
        options: dict[str, Any] | None = None,
        progress_callback: (
            Callable[[float, float | None, str | None], Awaitable[None]] | None
        ) = None,
    ) -> ProcessingResult:
        try:
            doc = await run_sync(_extract, content)
        except Exception as exc:  # noqa: BLE001 — mirror the native readers
            raise ProcessorError(f"ODF document parse failed: {exc}") from exc

        from odfkit.render import to_markdown  # local: keep import cost lazy

        text = to_markdown(doc)
        final = text + ("\n" if text else "")
        return ProcessingResult(
            text=final,
            metadata={
                "text_length": len(final),
                "parse_mode": "markdown",
                "odf_kind": doc.kind,
                "title": doc.title or "",
            },
            processor=self.name,
            success=True,
        )

    async def health_check(self) -> bool:
        try:
            import odfkit  # noqa: F401, PLC0415
        except ImportError:
            return False
        return True


def _extract(content: bytes):
    """Synchronous extraction half, run off the event loop."""
    import odfkit

    return odfkit.extract(content)
