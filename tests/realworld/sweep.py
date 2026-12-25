"""Robustness sweep: extract + render every corpus file, report status/time.

The no-crash gate for real-world files: every ``.odt/.ods/.odp`` in the corpus
must extract and render (Markdown + text + JSON) without an unhandled
exception — only ``OdfError`` is tolerated, and nothing may take > 30 s.

Usage:
    tests/realworld/sweep.py [corpus-dir ...]

Defaults to ``tests/realworld/corpus/`` (build it with ``make_corpus.sh``).
Exit 0 when there are no hard failures.
"""

from __future__ import annotations

import pathlib
import signal
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from odfkit import OdfError, extract  # noqa: E402
from odfkit.render import to_json, to_markdown, to_text  # noqa: E402

SUPPORTED = {".odt", ".ods", ".odp"}
TIMEOUT_S = 30


class Timeout(Exception):
    pass


def _alarm(signum, frame):  # noqa: ANN001
    raise Timeout(f"file took > {TIMEOUT_S}s")


def main() -> int:
    signal.signal(signal.SIGALRM, _alarm)
    dirs = [pathlib.Path(a) for a in sys.argv[1:]] or [pathlib.Path(__file__).parent / "corpus"]
    files = sorted(
        f for d in dirs for f in d.rglob("*") if f.suffix.lower() in SUPPORTED and f.is_file()
    )
    if not files:
        print("no corpus files found — run make_corpus.sh first")
        return 1

    rows: list[tuple[str, str, float, str]] = []
    for f in files:
        t0 = time.monotonic()
        status, detail = "ok", ""
        try:
            signal.alarm(TIMEOUT_S)
            try:
                doc = extract(f)
                md, txt, js = to_markdown(doc), to_text(doc), to_json(doc)
                assert js  # renderer smoke: all three must produce output
                n = len(doc.blocks) + len(doc.sheets) + len(doc.slides)
                detail = f"{doc.kind} title={doc.title!r} units={n} md={len(md)} txt={len(txt)}"
            finally:
                signal.alarm(0)
        except OdfError as e:
            status, detail = "odferror", str(e)[:80]
        except Timeout:
            status, detail = "TIMEOUT", f">{TIMEOUT_S}s"
        except Exception as e:  # noqa: BLE001 — the whole point of the sweep
            status, detail = f"FAIL:{type(e).__name__}", str(e)[:120]
        rows.append((status, f.name, time.monotonic() - t0, detail))

    for status, name, dt, detail in rows:
        print(f"{status:<22} {dt:>6.2f}s  {name}")
        if detail:
            print(f"{'':<31}{detail}")

    failures = [r for r in rows if r[0].startswith("FAIL") or r[0] == "TIMEOUT"]
    slow = [r for r in rows if r[2] > 5.0]
    ok = sum(1 for r in rows if r[0] == "ok")
    print(
        f"\n{len(rows)} files: {ok} ok, {len(rows) - ok} non-ok, "
        f"{len(failures)} hard failures, {len(slow)} slower than 5s"
    )
    for status, name, _, detail in failures:
        print(f"  FAILURE {name}: {status}: {detail}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
