#!/bin/sh
# The read-restore instrument, one command.
# Usage: sh kit/run-read-restore.sh          (CYCLES=320 by default; PYTHON=python3)
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
# repo layout has probes/ beside kit/; a flat download (gist) has them side by side
PROBES="$ROOT/probes"
[ -f "$PROBES/read-restore-cycle-probe.py" ] || PROBES="$HERE"
PY=${PYTHON:-python3}
CYCLES=${CYCLES:-320}
REPEATS=${REPEATS:-2}

echo "== host =="
uname -srm
"$PY" -V

echo "== instrument =="
CYCLES="$CYCLES" HERMES_REPO="${HERMES_REPO:-$ROOT}" "$PY" "$PROBES/read-restore-cycle-probe.py"

echo "== comparator (identity control) =="
CYCLES="$CYCLES" REPEATS="$REPEATS" HERMES_REPO="${HERMES_REPO:-$ROOT}" "$PY" "$PROBES/fix-delta-probe.py" | tail -6
