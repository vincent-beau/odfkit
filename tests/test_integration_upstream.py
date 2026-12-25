"""Integration simulation: the contrib adapter against the upstream contract.

``contrib/odf_processor.py`` is a drop-in file for
``cbcoutinho/nextcloud-mcp-server``'s ``document_processors/`` package. It
imports ``.base`` relatively (like every sibling processor), so testing it
standalone means simulating that placement: build a throwaway package whose
``base.py`` mirrors the upstream contract (``DocumentProcessor`` ABC,
``ProcessingResult`` fields, ``ProcessorError``), load the adapter inside it,
and run it against real fixtures.

The fake ``base.py`` below is a faithful stand-in for the real one (checked
against upstream HEAD at campaign time): same attribute/method names, same
result fields. Pydantic is replaced by a dataclass — field names and defaults
are what the adapter touches.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

REPO = Path(__file__).parent.parent
ADAPTER = REPO / "contrib" / "odf_processor.py"
FIXTURES = REPO / "tests" / "fixtures"

FAKE_BASE = '''\
"""Stand-in for nextcloud_mcp_server.document_processors.base (see test doc)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class ProcessorError(Exception):
    pass


@dataclass
class ProcessingResult:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    processor: str = ""
    success: bool = True
    error: str | None = None


class DocumentProcessor(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    def tier(self) -> str:
        return "fast"

    @property
    @abstractmethod
    def supported_mime_types(self) -> set[str]: ...

    @abstractmethod
    async def process(self, content: bytes, content_type: str, **kwargs) -> Any: ...

    async def health_check(self) -> bool:
        return True
'''


def _load_adapter(tmp_path: Path):
    """Load contrib/odf_processor.py inside a fake upstream package."""
    pkg_dir = tmp_path / "fake_processors"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text("")
    (pkg_dir / "base.py").write_text(FAKE_BASE)
    (pkg_dir / "odf.py").write_text(ADAPTER.read_text(encoding="utf-8"))

    pkg = types.ModuleType("fake_processors")
    pkg.__path__ = [str(pkg_dir)]
    sys.modules["fake_processors"] = pkg

    spec = importlib.util.spec_from_file_location("fake_processors.odf", pkg_dir / "odf.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fake_processors.odf"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_adapter_matches_upstream_contract(tmp_path: Path) -> None:
    mod = _load_adapter(tmp_path)
    proc = mod.OdfProcessor()

    # Contract surface (mirrors word.py / DocxProcessor).
    assert proc.name == "odfkit"
    assert proc.tier == "fast"
    assert proc.supported_mime_types == {
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
    }

    async def run() -> tuple[Any, Any]:
        ok = await proc.process(
            (FIXTURES / "rich.odt").read_bytes(),
            "application/vnd.oasis.opendocument.text",
            filename="rich.odt",
        )
        broken = None
        try:
            await proc.process(b"not a zip at all", "application/vnd.oasis.opendocument.text")
        except Exception as e:  # noqa: BLE001
            broken = e
        return ok, broken

    result, broken = asyncio.run(run())

    # ProcessingResult shape + content (same conventions as the OOXML readers).
    assert result.success is True
    assert result.processor == "odfkit"
    assert result.error is None
    assert result.text.startswith("# Title Here")
    assert result.metadata["text_length"] == len(result.text)
    assert result.metadata["parse_mode"] == "markdown"
    assert result.metadata["odf_kind"] == "odt"
    assert result.metadata["title"] == "Title Here"

    # Broken container -> ProcessorError (upstream's failure convention),
    # never a bare OdfError leaking into the registry.
    assert broken is not None
    assert type(broken).__name__ == "ProcessorError"
    assert "ODF document parse failed" in str(broken)


def test_adapter_health_check_and_spreadsheet(tmp_path: Path) -> None:
    mod = _load_adapter(tmp_path)
    proc = mod.OdfProcessor()
    assert asyncio.run(proc.health_check()) is True

    async def run() -> Any:
        return await proc.process(
            (FIXTURES / "data.ods").read_bytes(),
            "application/vnd.oasis.opendocument.spreadsheet",
        )

    result = asyncio.run(run())
    assert result.success is True
    assert result.metadata["odf_kind"] == "ods"
    assert "## " in result.text  # sheet headings render as markdown headings
