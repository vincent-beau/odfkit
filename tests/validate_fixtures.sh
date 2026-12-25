#!/usr/bin/env bash
# Validate the test fixtures against the official ODF schemas using the TDF
# ODF Validator (odftoolkit.org — the tool LibreOffice developers use; see
# https://dev.blog.documentfoundation.org/2026/01/22/validating-odf-and-ooxml-files/).
#
# Why this exists: ODF conformance is defined by the spec's RELAX NG schemas
# plus qualitative clauses — OASIS publishes no consumer test suite. Schema-
# validating our fixtures is the closest formal gate available, and ties
# fixture provenance to the official tooling.
#
# Extended-conformance mode (-e) tolerates LibreOffice extension elements
# (loext:*), which are legal in the wild but outside the base schema.
#
# Optional dev tooling: needs java + network on first run (jar cached under
# tests/.cache/, gitignored). Skips cleanly when java is missing.
#
# Usage: tests/validate_fixtures.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v java >/dev/null 2>&1; then
  echo "skip: java not found (ODF Validator needs a JRE)"
  exit 0
fi

CACHE=tests/.cache
ZIP="$CACHE/odftoolkit-0.13.0-bin.zip"
JAR="$CACHE/odftoolkit/odfvalidator-0.13.0-jar-with-dependencies.jar"

if [ ! -f "$JAR" ]; then
  mkdir -p "$CACHE"
  echo "downloading ODF Validator 0.13.0 (one-time, ~cached)..."
  curl -fsSL -o "$ZIP" \
    "https://github.com/tdf/odftoolkit/releases/download/v0.13.0/odftoolkit-0.13.0-bin.zip"
  python3 -m zipfile -e "$ZIP" "$CACHE/odftoolkit"
fi

status=0
for f in tests/fixtures/*.odt tests/fixtures/*.ods; do
  [ -e "$f" ] || continue
  echo "validating $f ..."
  if ! java -jar "$JAR" -e "$f"; then
    echo "FAILED: $f"
    status=1
  fi
done
[ "$status" -eq 0 ] && echo "all fixtures conform (extended conformance mode)"
exit "$status"