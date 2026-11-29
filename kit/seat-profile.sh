#!/usr/bin/env bash
# SEAT-PROFILE — what this machine has, what it lacks, and the depth it can afford.
#
# The rule: adapt DEPTH (cycles, timeouts), never BREADTH (cases, scenarios, verdicts).
# A reduced-depth run proves the same properties on a smaller canvas; a reduced-breadth
# run would silently measure less and call it a pass.
#
#   source kit/seat-profile.sh          # exports SEAT_* and CYCLES/ANCHOR_CYCLES
#   kit/seat-profile.sh --json          # the profile as one line of JSON
set -u

SEAT_ARCH=$(uname -m 2>/dev/null || echo unknown)
SEAT_CORES=$(nproc 2>/dev/null || echo 1)
SEAT_MEM_KB=$(awk '/MemTotal/{print $2}' /proc/meminfo 2>/dev/null || echo 0)
SEAT_SWAP_KB=$(awk '/SwapTotal/{print $2}' /proc/meminfo 2>/dev/null || echo 0)
SEAT_PY=$(${PYTHON:-python3} -V 2>&1 | head -1)
have() { command -v "$1" >/dev/null 2>&1 && printf yes || printf no; }
SEAT_RSYNC=$(have rsync); SEAT_FLOCK=$(have flock); SEAT_TIMEOUT=$(have timeout)
SEAT_SHA=$(have sha256sum); SEAT_TAR=$(have tar); SEAT_MKTEMP=$(have mktemp)

SEAT_CLASS=standard
if [ "${SEAT_CORES:-1}" -le 1 ] && [ "${SEAT_MEM_KB:-0}" -lt 1200000 ]; then
    SEAT_CLASS=small
fi

if [ "$SEAT_CLASS" = small ]; then
    CYCLES=${CYCLES:-40}            # instrument depth
    ANCHOR_CYCLES=${ANCHOR_CYCLES:-60}
    SEAT_TIMEOUT_S=${SEAT_TIMEOUT_S:-1800}
else
    CYCLES=${CYCLES:-120}
    ANCHOR_CYCLES=${ANCHOR_CYCLES:-320}
    SEAT_TIMEOUT_S=${SEAT_TIMEOUT_S:-2400}
fi
export CYCLES ANCHOR_CYCLES SEAT_TIMEOUT_S SEAT_CLASS SEAT_ARCH SEAT_CORES SEAT_MEM_KB

SEAT_JSON=$(printf '{"arch":"%s","cores":%s,"mem_kb":%s,"swap_kb":%s,"class":"%s","python":"%s","has":{"rsync":"%s","flock":"%s","timeout":"%s","sha256sum":"%s","tar":"%s","mktemp":"%s"},"cycles":%s,"anchor_cycles":%s}' \
    "$SEAT_ARCH" "${SEAT_CORES:-1}" "${SEAT_MEM_KB:-0}" "${SEAT_SWAP_KB:-0}" "$SEAT_CLASS" "$SEAT_PY" \
    "$SEAT_RSYNC" "$SEAT_FLOCK" "$SEAT_TIMEOUT" "$SEAT_SHA" "$SEAT_TAR" "$SEAT_MKTEMP" \
    "$CYCLES" "$ANCHOR_CYCLES")

if [ "${1:-}" = "--json" ]; then
    printf '%s\n' "$SEAT_JSON"
    exit 0
fi

printf 'SEAT %s  class=%s  arch=%s  cores=%s  mem=%sMB  swap=%sMB  python=%s\n' \
    "$(hostname 2>/dev/null || echo seat)" "$SEAT_CLASS" "$SEAT_ARCH" "${SEAT_CORES:-1}" \
    "$(( ${SEAT_MEM_KB:-0} / 1024 ))" "$(( ${SEAT_SWAP_KB:-0} / 1024 ))" "$SEAT_PY"
printf 'UTILS rsync=%s flock=%s timeout=%s sha256sum=%s tar=%s mktemp=%s\n' \
    "$SEAT_RSYNC" "$SEAT_FLOCK" "$SEAT_TIMEOUT" "$SEAT_SHA" "$SEAT_TAR" "$SEAT_MKTEMP"
printf 'DEPTH cycles=%s anchor_cycles=%s timeout=%ss (breadth unchanged)\n' \
    "$CYCLES" "$ANCHOR_CYCLES" "$SEAT_TIMEOUT_S"
