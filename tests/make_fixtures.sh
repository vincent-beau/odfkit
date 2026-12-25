#!/usr/bin/env bash
# Regenerate tests/fixtures/*.od{t,s} from the source documents in
# tests/fixtures/source/ using LibreOffice, plus the deterministic
# random-bytes corpus file (agents.md §5).
#
# Golden fixtures are regenerated, never hand-edited — this script is the
# source of truth for provenance. Requires `soffice` on PATH.
#
# Usage: tests/make_fixtures.sh   (PYTHON=... to pick the interpreter)
set -euo pipefail
cd "$(dirname "$0")/.."

SRC=tests/fixtures/source
OUT=tests/fixtures
PY="${PYTHON:-python3}"
LO_TMP="$(mktemp -d)"
trap 'rm -rf "$LO_TMP"' EXIT

for pair in "rich.docx:odt" "merge.docx:odt" "edge.docx:odt" "data.xlsx:ods"; do
  src="${pair%%:*}"
  fmt="${pair##*:}"
  echo "converting source/$src -> $fmt"
  soffice "-env:UserInstallation=file://$LO_TMP/profile" --headless \
    --convert-to "$fmt" --outdir "$OUT" "$SRC/$src"
done

# Deterministic non-ZIP bytes for the robustness gate (agents.md §5.4).
# Fixed seed: regenerating must not churn the committed file.
"$PY" - <<'PYEOF'
import pathlib
import random

rng = random.Random(20261225)
pathlib.Path("tests/fixtures/corpus/random-bytes.odt").write_bytes(
    bytes(rng.getrandbits(8) for _ in range(4096))
)
print("wrote tests/fixtures/corpus/random-bytes.odt")
PYEOF

echo "fixtures regenerated in $OUT/"