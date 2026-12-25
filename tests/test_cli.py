"""CLI: output formats, ``-o`` file writing, error exit codes.

The library contract is that malformed input raises :class:`OdfError`; the CLI
turns that into a friendly stderr message and exit code 2 (agents.md §2).
"""

import json
from pathlib import Path

from odfkit.__main__ import main

FIXTURES = Path(__file__).parent / "fixtures"


def test_cli_markdown_to_stdout(capsys) -> None:
    rc = main([str(FIXTURES / "rich.odt")])
    assert rc == 0
    assert capsys.readouterr().out.startswith("# Title Here")


def test_cli_json(capsys) -> None:
    rc = main([str(FIXTURES / "rich.odt"), "-f", "json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["kind"] == "odt"
    assert data["title"] == "Title Here"


def test_cli_text(capsys) -> None:
    rc = main([str(FIXTURES / "data.ods"), "-f", "text"])
    assert rc == 0
    assert "Header\tNum\tDate" in capsys.readouterr().out


def test_cli_output_file(tmp_path, capsys) -> None:
    out = tmp_path / "out.md"
    rc = main([str(FIXTURES / "merge.odt"), "-o", str(out)])
    assert rc == 0
    assert capsys.readouterr().out == ""  # nothing on stdout with -o
    assert out.read_text(encoding="utf-8").startswith("# MergeTest")


def test_cli_broken_input(tmp_path, capsys) -> None:
    bad = tmp_path / "bad.odt"
    bad.write_bytes(b"not a zip file")
    rc = main([str(bad)])
    assert rc == 2
    err = capsys.readouterr().err
    assert err.startswith("error:") and "not a valid ODF/ZIP container" in err


def test_cli_missing_file(tmp_path, capsys) -> None:
    rc = main([str(tmp_path / "nope.odt")])
    assert rc == 2
    assert capsys.readouterr().err.startswith("error:")
