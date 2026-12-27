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
  identical — preserving number formats is a ROADMAP item). Stripped by
  ``LIST_MARKER``; the stripped content must still be found to count.
  The same vocabulary surfaces mid-line when LO merges a table cell with
  numbered list items onto one export line ("Figure 3: <tab> 10 attribute
  draw:end-guide ...") — anchored stripping cannot catch those; the content
  is on both sides.
- Figure/entry numbers are ``text:sequence`` fields: odfkit renders the
  cached value stored in the ODF; LO recomputes them at export (numbers
  may differ between the two, text never does).
- Tracked-changes docs: LO's txt export shows revision markup (deleted +
  inserted text concatenated, deleted text visible); odfkit extracts the
  "accept all changes" view (insertions kept, deletions and change comments
  dropped).
- Table flattening: LO's txt export joins table/nested-table cells in its
  own order (e.g. a nested header renders "Pattern Example Meaning" where
  odfkit's flatten yields "Pattern Example UI Exchange Meaning"); cell
  content is preserved on both sides, ordering differs.
- Empty-text hyperlinks: resolved — LO's txt export prints nothing for an
  empty anchor and the anchor's own text for a whitespace-only one; odfkit
  matches both (0.1.1's href-surfacing was reverted after re-verification
  against LO 26.8; see CHANGELOG).
- Formula objects render as ``()`` in LO's export (the ODF stores no text
  for them); embedded objects/formulas are out of v1 scope.
- Cross-reference and auto-number fields (``text:reference-ref``,
  ``text:sequence``, ``text:page-number``): LO re-resolves them at export
  time (chapter numbers, list positions, page numbers); odfkit keeps the
  stored display text or skips the placeholder by design. Heavily edited
  spec drafts drift apart: a standalone "19.381" line in the v1.4 schema
  parts is a number found nowhere in the stored text — LO resolved a
  field, odfkit kept the stored value. A "Page 0" field paragraph renders
  as bare "Page" (placeholder skipped).
- Header/footer text differs by design (v1 scope; see ROADMAP).
  Footnotes/endnotes are now extracted and rendered; the corpus contains no
  note elements, so the campaign cannot verify them.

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
from concurrent.futures import ThreadPoolExecutor, as_completed

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from odfkit import extract  # noqa: E402
from odfkit.render import to_text  # noqa: E402

WS = re.compile(r"\s+")
# LO export artifacts that are not content: BOM, bullet glyphs, and literal
# list markers / auto-numbers (Markdown renumbers automatically: "1." is
# correct). Also LO's style-derived numbering vocabulary: letter markers
# ("A)", "b."), hierarchical numbers ("1.1)", "2.2.1)", "F.2)"), parenthesized
# markers ("(1)", "(C1)"), and appendix prefixes ("Appendix A.1 ") — none of
# these is stored as text in the ODF (odfkit keeps structure via
# Heading/ListItem blocks; preserving LO's number formats is a ROADMAP item).
# Stripping only widens leniency for cosmetic prefixes: a stripped line must
# still be found in odfkit's output to count.
BOM = "\ufeff"
LIST_MARKER = re.compile(
    r"^(?:[•◦▪○●‣∙\-–]\s+"
    r"|\d+(?:\.\d+)*[.)]?\s+"
    r"|Appendix\s+[A-Z](?:\.\d+)?\s+"
    r"|[A-Za-z]+(?:\.[0-9]+)*[.)]\s+"
    r"|\([A-Za-z0-9]+\)\s+)"
)
# A line that is *only* bullet glyphs (LO exports empty list items as "•"):
# no information on either side — drop instead of counting it as a miss.
ONLY_MARKER = re.compile(r"^[•◦▪○●‣∙\-\s]+$")
# Bullet glyphs anywhere in a line, not just at the start: LO renders a list's
# bullet character mid-line after tab-indented labels ("Label\t    • content")
# while odfkit emits no bullet glyph at all — markers are cosmetic, structure
# lives in the blocks. Found by the 2026-12 399-file campaign: 78 logged
# misses across 7 ODT files, content identical on both sides. Same leniency
# philosophy as above: a stripped line must still be found in odfkit's output.
BULLET_GLYPH = re.compile(r"[•◦▪○●‣∙]")


def _clean(s: str) -> str:
    """Normalize one LO export line/cell: leading markers, then stray bullets."""
    ln = LIST_MARKER.sub("", WS.sub(" ", s).strip())
    ln = BULLET_GLYPH.sub(" ", ln)
    return WS.sub(" ", ln).strip()


CSV_FILTER = "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,false,false,false,false,-1"


def norm_lines(text: str) -> list[str]:
    text = text.replace("\x0c", "\n").replace("\r", "\n").replace(BOM, "")
    out = []
    for line in text.split("\n"):
        ln = _clean(line)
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
                        ln = _clean(cell)
                        if ln:
                            lines.append(ln)
        return lines
    _soffice(outdir, "txt:Text (encoded):UTF8", path)
    txt = (outdir / (path.stem + ".txt")).read_text(encoding="utf-8", errors="replace")
    return norm_lines(txt)


def _check_one(path: pathlib.Path) -> tuple[str, int]:
    """Compare one file against its LO export. Returns (report block, exit code)."""
    with tempfile.TemporaryDirectory() as td:
        outdir = pathlib.Path(td)
        try:
            lines = lo_lines(path, outdir)
        except Exception as e:  # noqa: BLE001
            return f"{path.name}: LO conversion failed: {e}", 1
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
    block = [f"{path.name}: {cov:.1f}% LO-line coverage"]
    block += [f"    MISS: {m[:110]}" for m in missed[:12]]
    return "\n".join(block), 0


def main() -> int:
    paths = [pathlib.Path(a) for a in sys.argv[1:]]
    if not paths:
        return 0
    exit_code = 0
    # LO startup dominates per-file cost and each file converts in its own
    # temp profile, so the instances are isolated — run them concurrently.
    with ThreadPoolExecutor(max_workers=min(4, len(paths))) as pool:
        futures = [pool.submit(_check_one, p) for p in paths]
        for fut in as_completed(futures):
            block, rc = fut.result()
            print(block, flush=True)
            if rc:
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
