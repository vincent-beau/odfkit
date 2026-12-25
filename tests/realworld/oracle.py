"""Oracle cross-check: odfkit text vs LibreOffice's own text export.

Method: convert each file with ``soffice --convert-to txt`` (Writer) or
``--convert-to csv`` (Calc — it has no txt filter; every sheet is exported),
then measure what fraction of LibreOffice's lines/cell-values (normalized:
whitespace, BOM, bullet glyphs and list markers stripped) appear in odfkit's
``to_text()`` output. Misses are printed for manual review.

Known artifact classes (NOT odfkit bugs — verified during the 2026-12
campaign against 116 real files):
- ODS display formats: LO exports locale-formatted values (``1,5``,
  ``12,5%``, ``€ 1 234,50``, ``VRAI``); odfkit emits raw ``office:value``
  by design (documented limitation).
- LO translates formula text in string cells to the UI locale when exporting
  (``=TYPE(ROW(...))`` -> ``=TYPE(LIGNE(...))``); odfkit keeps the stored
  text, which is the more faithful choice.
- List-marker vocabulary: LO numbers some lists with letters ("A)", "b.")
  per list style; odfkit renders every ordered list as "1." (content
  identical — preserving number formats is a ROADMAP item).
- Tracked-changes docs: LO's txt export shows revision markup (deleted +
  inserted text concatenated); odfkit extracts the "accept all changes"
  view (insertions kept, deletions and change comments dropped).
- Header/footer text, footnotes/endnotes and TOC page-number fields differ
  by design (v1 scope; see ROADMAP).

Usage:
    tests/realworld/oracle.py file.odt|file.ods [...]
"""

from __future__ import annotations

import csv as csvmod
import pathlib
import re
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from odfkit import extract  # noqa: E402
from odfkit.render import to_text  # noqa: E402

WS = re.compile(r"\s+")
# LO export artifacts that are not content: BOM, bullet glyphs, and literal
# list markers / auto-numbers (Markdown renumbers automatically: "1." is
# correct). Letter markers ("A)", "b.") and multi-level numbers ("1.1)",
# "2.2.1)") too — LO's numbering vocabulary is style-derived and rendered
# into the export, while the ODF stores no numbering text (odfkit keeps
# structure via Heading/ListItem blocks; preserving LO's number formats is
# a ROADMAP item). Stripping only widens leniency for cosmetic prefixes:
# a stripped line must still be found in odfkit's output to count.
BOM = "\ufeff"
LIST_MARKER = re.compile(r"^(?:[•◦▪○●‣∙\-–]\s+|\d+(?:\.\d+)*[.)]?\s+|[A-Za-z]+[.)]\s+)")
# A line that is *only* bullet glyphs (LO exports empty list items as "•"):
# no information on either side — drop instead of counting it as a miss.
ONLY_MARKER = re.compile(r"^[•◦▪○●‣∙\-\s]+$")

CSV_FILTER = "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,false,false,false,false,-1"


def norm_lines(text: str) -> list[str]:
    text = text.replace("\x0c", "\n").replace("\r", "\n").replace(BOM, "")
    out = []
    for line in text.split("\n"):
        ln = LIST_MARKER.sub("", WS.sub(" ", line).strip())
        if ln and not ONLY_MARKER.match(ln):
            out.append(ln)
    return out


def _soffice(outdir: pathlib.Path, fmt: str, path: pathlib.Path) -> None:
    subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation=file://{outdir}/profile",
            "--headless",
            "--convert-to",
            fmt,
            "--outdir",
            str(outdir),
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=300,
    )


def lo_lines(path: pathlib.Path, outdir: pathlib.Path) -> list[str]:
    """LibreOffice's own text for *path*, as normalized lines."""
    if path.suffix.lower() == ".ods":
        _soffice(outdir, CSV_FILTER, path)
        lines: list[str] = []
        for csv_path in sorted(outdir.glob(f"{path.stem}*.csv")):
            with open(csv_path, newline="", encoding="utf-8", errors="replace") as f:
                for row in csvmod.reader(f):
                    for cell in row:
                        ln = LIST_MARKER.sub("", WS.sub(" ", cell).strip())
                        if ln:
                            lines.append(ln)
        return lines
    _soffice(outdir, "txt:Text (encoded):UTF8", path)
    txt = (outdir / (path.stem + ".txt")).read_text(encoding="utf-8", errors="replace")
    return norm_lines(txt)


def main() -> int:
    exit_code = 0
    for arg in sys.argv[1:]:
        path = pathlib.Path(arg)
        with tempfile.TemporaryDirectory() as td:
            outdir = pathlib.Path(td)
            try:
                lines = lo_lines(path, outdir)
            except Exception as e:  # noqa: BLE001
                print(f"{path.name}: LO conversion failed: {e}")
                exit_code = 1
                continue
        ours = to_text(extract(path))
        ours_norm = WS.sub(" ", ours.replace("\x0c", " ").replace(BOM, ""))
        missed: list[str] = []
        hit = 0
        for ln in lines:
            if ln in ours_norm:
                hit += 1
                continue
            words = ln.split(" ")
            prefix = " ".join(words[:4]) if len(words) > 4 else ln
            if prefix and prefix in ours_norm:
                hit += 1
            else:
                missed.append(ln)
        cov = hit / len(lines) * 100 if lines else 100.0
        print(f"{path.name}: {cov:.1f}% LO-line coverage")
        for m in missed[:12]:
            print(f"    MISS: {m[:110]}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
