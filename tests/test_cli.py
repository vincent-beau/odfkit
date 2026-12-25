"""CLI: output formats, ``-o`` file writing, error exit codes.

The library contract is that malformed input raises :class:`OdfError`; the CLI
turns that into a friendly stderr message and exit code 2 (agents.md §2).
"""

import json
import subprocess
import sys
from pathlib import Path

from odfkit.__main__ import main

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]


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


def test_module_invocation_end_to_end() -> None:
    # Shell level: `python -m odfkit` must work through the __main__ guard —
    # in-process main() calls cannot catch a broken guard or exit wiring.
    proc = subprocess.run(
        [sys.executable, "-m", "odfkit", str(FIXTURES / "rich.odt")],
        capture_output=True,
        text=True,
        cwd=REPO,
        timeout=60,
    )
    assert proc.returncode == 0
    assert proc.stdout.startswith("# Title Here")


def test_module_invocation_broken_input(tmp_path: Path) -> None:
    bad = tmp_path / "bad.odt"
    bad.write_bytes(b"not a zip file")
    proc = subprocess.run(
        [sys.executable, "-m", "odfkit", str(bad)],
        capture_output=True,
        text=True,
        cwd=REPO,
        timeout=60,
    )
    assert proc.returncode == 2
    assert proc.stderr.startswith("error:")
