"""Structured mutation fuzzing: the OdfError-only contract under abuse.

Two mutation layers, applied to real corpus files:

1. **Byte level** — flips/inserts/deletes/truncations on the raw file:
   exercises the container guards (zip open, part-size cap, mimetype).
2. **XML level** — re-zips the file with a mutated ``content.xml``
   (corrupted tags/attributes, dropped or duplicated elements, mid-stream
   truncation, injected nesting): exercises the parsers and extractors.

Every case must either extract cleanly or raise :class:`OdfError` — anything
else (or a hang past the alarm) is a failure. Deterministic seed by default,
so a failing case can be reproduced and pinned as a regression test.

Usage:
    tests/realworld/fuzz.py [cases] [seed] [files...]

Defaults: 500 cases, seed 42, a mixed sample of fixtures + TC corpus files.
"""

from __future__ import annotations

import io
import pathlib
import random
import signal
import sys
import zipfile

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from odfkit import OdfError, extract  # noqa: E402
from odfkit.render import to_json, to_markdown, to_text  # noqa: E402

FIXTURES = REPO / "tests" / "fixtures"
TC = REPO / "tests" / "realworld" / "corpus" / "tc"
TIMEOUT_S = 10

DEFAULT_FILES = [
    FIXTURES / "rich.odt",
    FIXTURES / "merge.odt",
    FIXTURES / "edge.odt",
    FIXTURES / "data.ods",
    TC / "3821 Luminance.odp",
    TC / "3943 mimetype of image diverse.odp",
]

# XML mutations, applied to the content.xml text.
TAG_CHARS = "abcdefghijklmnopqrstuvwxyz-"


def _mutate_xml_text(xml: str, rng: random.Random) -> str:
    kind = rng.randrange(6)
    if kind == 0 and len(xml) > 10:  # truncate mid-stream
        return xml[: rng.randrange(1, len(xml))]
    if kind == 1:  # corrupt a random tag name
        i = xml.find("<")
        if i >= 0:
            j = xml.find(">", i)
            if j > i:
                tag = list(xml[i + 1 : j])
                if tag:
                    k = rng.randrange(len(tag))
                    tag[k] = rng.choice(TAG_CHARS)
                return xml[: i + 1] + "".join(tag) + xml[j:]
        return xml
    if kind == 2:  # drop a random attribute value
        i = xml.find('="')
        if i >= 0:
            j = xml.find('"', i + 2)
            if j > i:
                return xml[: i + 2] + "¿broken¿" + xml[j:]
        return xml
    if kind == 3:  # duplicate a random chunk (nesting/structure abuse)
        if len(xml) > 100:
            i = rng.randrange(0, len(xml) - 50)
            j = min(len(xml), i + rng.randrange(10, 50))
            return xml[:i] + xml[i:j] + xml[i:] + xml[j:]
        return xml
    if kind == 4:  # inject deep nesting around a random point
        if len(xml) > 50:
            i = rng.randrange(0, len(xml))
            depth = rng.randrange(1, 60)
            inject = "<text:p>" * depth + "</text:p>" * depth
            return xml[:i] + inject + xml[i:]
        return xml
    # kind == 5: random byte noise inside the XML
    b = bytearray(xml.encode("utf-8", "replace"))
    for _ in range(rng.randrange(1, 6)):
        if b:
            b[rng.randrange(len(b))] = rng.randrange(256)
    return b.decode("utf-8", "replace")


def _mutate_bytes(data: bytes, rng: random.Random) -> bytes:
    b = bytearray(data)
    for _ in range(rng.randrange(1, 8)):
        if not b:
            break
        op = rng.randrange(4)
        i = rng.randrange(len(b))
        if op == 0:
            b[i] = rng.randrange(256)
        elif op == 1:
            del b[i]
        elif op == 2:
            b.insert(i, rng.randrange(256))
        else:
            del b[i:]
    return bytes(b)


def _remux(original: bytes, content_xml: bytes) -> bytes:
    """Re-zip *original* with a replaced content.xml (stored mimetype first)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as src:
        names = src.namelist()
        with zipfile.ZipFile(out, "w") as dst:
            for name in names:
                data = content_xml if name == "content.xml" else src.read(name)
                dst.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


class Timeout(Exception):
    pass


def _alarm(signum, frame):  # noqa: ANN001
    raise Timeout(f"fuzz case took > {TIMEOUT_S}s")


def run_case(data: bytes, layer: str) -> None:
    """One fuzz case: extract + render, OdfError-or-success only."""
    try:
        doc = extract(data)
        to_markdown(doc)
        to_text(doc)
        to_json(doc)
    except OdfError:
        pass  # the contract: broken input degrades to the one documented error


def main() -> int:
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 42
    files = [pathlib.Path(a) for a in sys.argv[3:]] or [f for f in DEFAULT_FILES if f.exists()]
    if not files:
        print("no input files found")
        return 1
    rng = random.Random(seed)
    signal.signal(signal.SIGALRM, _alarm)
    failures = 0
    for n in range(cases):
        path = rng.choice(files)
        try:
            original = path.read_bytes()
        except OSError:
            continue
        layer = "xml" if rng.random() < 0.7 else "bytes"
        try:
            if layer == "bytes":
                mutated = _mutate_bytes(original, rng)
            else:
                with zipfile.ZipFile(io.BytesIO(original)) as zf:
                    xml = zf.read("content.xml")
                mutated = _remux(
                    original,
                    _mutate_xml_text(xml.decode("utf-8", "replace"), rng).encode(
                        "utf-8", "replace"
                    ),
                )
        except Exception:  # noqa: BLE001 — mutation machinery itself broke
            continue
        signal.alarm(TIMEOUT_S)
        try:
            run_case(mutated, layer)
        except Timeout as e:
            failures += 1
            print(f"case {n} ({path.name}, {layer}): TIMEOUT: {e}")
        except Exception as e:  # noqa: BLE001 — the contract violation we hunt
            failures += 1
            print(f"case {n} ({path.name}, {layer}): {type(e).__name__}: {e}")
            # Keep the failing input for repro (seed is deterministic).
            out = pathlib.Path("/tmp/opencode/fuzz-failures")
            out.mkdir(parents=True, exist_ok=True)
            (out / f"case-{n}-{path.stem}.{layer}.bin").write_bytes(mutated)
        finally:
            signal.alarm(0)
    print(f"\n{cases} cases (seed {seed}): {failures} contract violations")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
