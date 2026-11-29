#!/usr/bin/env bash
# The attack battery — one command, declared expectations, caught/missed table.
#
# Runs the instrument and the read-API probe against every mutant in kit/mutants/
# and asserts the verdict each one MUST produce. A mutant that still passes is a
# hole in the instrument, and this script exits non-zero for it.
#
#   bash kit/run-attack-battery.sh            # full battery
#   CYCLES=60 bash kit/run-attack-battery.sh  # quick pass
#
# Requires: HERMES_REPO pointing at a checkout containing the pin (refs/pull/141876/head),
# and a Python that can run the probes (3.10+).
set -u
# the battery is heavy on a small seat: two concurrent runs on one core thrash and time out
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
cd "$ROOT" || { echo "FATAL: cannot cd to $ROOT"; exit 2; }
# Everything handed to the interpreter is RELATIVE to this directory. A relative path has no
# namespace: it means the same thing to bash and to python.exe, so no conversion can be forgotten.
PYHERE=kit
# one place knows about namespaces and missing utilities: kit/lib/portable.sh
. "$HERE/lib/portable.sh"
if command -v flock >/dev/null 2>&1; then
    exec 8>"${TMPDIR:-/tmp}/attack-battery.lock" || exit 2
    flock -n 8 || { echo "BATTERY: BUSY — another battery holds the lock"; exit 4; }
fi   # macOS has no flock; a CI seat runs one battery at a time by construction
PY=${PYTHON:-python3}
# PYTHON may be a command line (e.g. "uv run --no-project --python 3.15.2 -- python")
run_py() { $PY "$@"; }
CYCLES=${CYCLES:-320}
ANCHOR_CYCLES=${ANCHOR_CYCLES:-320}
# Scratch stays inside the repo: mktemp -d returns an MSYS path (/tmp/...) under Git Bash, and a
# native Python reads that as \tmp\... on the current drive — the mutant is written to one namespace
# and read from the other, which surfaces as FileNotFoundError and looks like a missing file.
OUT=${OUT:-${ROOT:-.}/.battery-tmp}
mkdir -p "$OUT" 2>/dev/null
# "." because we are already in the repo: a relative path is the same string to bash, to
# python and to git.exe, so no namespace conversion can be forgotten or double-applied.
export HERMES_REPO=${HERMES_REPO:-.}

pass=0; fail=0; rows=""
record() { # name expected actual ok
  rows="$rows
  $1|$2|$3|$4"
  if [ "$4" = "OK" ]; then pass=$((pass+1)); else fail=$((fail+1)); fi
}

echo "== generating mutants from the pinned store =="
set -o pipefail
run_py "kit/mutants/make_mutants.py" --out "${OUT#"$ROOT"/}" | sed 's/^/  /' || exit 2

echo "== anchor (honest run) =="
anchor=$(CYCLES=$ANCHOR_CYCLES run_py "probes/read-restore-cycle-probe.py" 2>&1)
arec=$(printf '%s' "$anchor" | grep -aoE 'RECEIPT_SHA256: [0-9a-f]{64}' | tail -1 | cut -d' ' -f2)
ares=$(printf '%s' "$anchor" | grep -aoE 'RESULT: [A-Z ]+' | tail -1)
# At full depth the anchor must reproduce the published receipt exactly. At reduced depth
# (small seat) the receipt is RECORDED, and the assertion is ALL PASS at that depth.
if [ "$ANCHOR_CYCLES" != "320" ] && [ "$ares" = "RESULT: ALL PASS" ] && [ -n "$arec" ]; then
  record "anchor" "ALL PASS @ ${ANCHOR_CYCLES}c" "${arec:0:16}… / $ares" OK
  echo "  anchor receipt at ${ANCHOR_CYCLES} cycles: $arec (depth reduced, breadth unchanged)"
elif [ "$arec" = "9e45b168282a9b97ccb5797373bff97230200348ebbce0321307c6f62735c462" ] && [ "$ares" = "RESULT: ALL PASS" ]; then
  record "anchor" "9e45b168… / ALL PASS" "${arec:0:16}… / $ares" OK
else
  record "anchor" "9e45b168… / ALL PASS" "${arec:0:16}… / $ares" MISSED
fi

run_case() { # mutant expected-mode(probe|instrument) expected-verdict(file)
  local m=$1 probe=$2 want=$3
  local out allow="ALLOW_UNVERIFIED_STORE=1"
  # a byte-flip case is expected to be refused by the gate: do NOT unlock it
  [ "$want" = "FATAL" ] && allow=""
  if [ "$probe" = "instrument" ]; then
    out=$(env $allow STORE_FILE="${OUT#"$ROOT"/}/$m" CYCLES=$CYCLES $PY "probes/read-restore-cycle-probe.py" 2>&1)
  else
    out=$(env $allow STORE_FILE="${OUT#"$ROOT"/}/$m" $PY "probes/read-api-probe.py" 2>&1)
  fi
  local got
  got=$(printf '%s' "$out" | grep -aoE 'RESULT: [A-Z ]+|FATAL: [a-zA-Z]+' | tail -1)
  if printf '%s' "$got" | grep -q "$want"; then record "$m" "$want" "$got" OK
  else record "$m" "$want" "$got" MISSED; printf '\n--- %s output ---\n%s\n' "$m" "$out" | tail -25; fi
}

echo "== the battery =="
run_case store_noop.py       instrument "FINDING"
run_case store_append.py     instrument "FINDING"
run_case store_droppingK.py  instrument "FINDING"
run_case store_benignflip.py instrument "FATAL"
run_case store_onebyteflip.py instrument "FATAL"
run_case store_brokenread.py readapi    "FINDING"

# --- both directions: the round-trip probe, positive and negative ---
rt_case() { # label store(optional) expected
  local label=$1 store=$2 want=$3 out got
  if [ -n "$store" ]; then
    out=$(env ALLOW_UNVERIFIED_STORE=1 STORE_FILE="${OUT#"$ROOT"/}/$store" OPS=20 READS=5 $PY "probes/roundtrip-probe.py" 2>&1)
  else
    out=$(env OPS=20 READS=5 $PY "probes/roundtrip-probe.py" 2>&1)
  fi
  got=$(printf '%s' "$out" | grep -aoE 'RESULT: [A-Z ]+|FATAL: [a-zA-Z]+' | tail -1)
  if printf '%s' "$got" | grep -q "$want"; then record "$label" "$want" "$got" OK
  else record "$label" "$want" "$got" MISSED; printf '\n--- %s output ---\n%s\n' "$label" "$out" | tail -20; fi
}
rt_case "roundtrip (honest)" ""                       "ALL PASS"
rt_case "roundtrip (read lies)" store_brokenread.py    "FINDING"

# diversity axis: the independent reader must agree with the store on a benign fixture
div_case() {
  local out mem verdict
  out=$(env OPS=20 READS=5 WRITE_VIEW="${OUT#"$ROOT"/}/view.txt" $PY "probes/roundtrip-probe.py" 2>&1)
  # take the whole rest of the line: a Windows path can contain spaces, and cut -f2 would
  # truncate it into a file that never existed
  mem=$(printf '%s' "$out" | sed -n 's/^MEMORY_FILE:[[:space:]]*//p' | head -1)
  if [ -n "$mem" ]; then
    verdict=$($PY "kit/independent-reader.py" --file "$mem" --compare "${OUT#"$ROOT"/}/view.txt" 2>&1 | grep -aoE "AGREE *: (True|False)" | grep -oE "True|False")
    if [ "$verdict" = "True" ]; then record "independent reader" "AGREE True" "AGREE True" OK
    else record "independent reader" "AGREE True" "AGREE ${verdict:-none}" MISSED; fi
  else
    record "independent reader" "AGREE True" "no MEMORY_FILE" MISSED
  fi
}
div_case

# the ice-breaker: three declared behaviours through the amplified harness
kb_case() { # label stub expected
  local label=$1 stub=$2 want=$3 out got
  out=$(KAREN_RESPONDER="$PY $PYHERE/escalation-evidence/stub-$stub.py" $PY "probes/escalation-evidence.py" 2>&1)
  got=$(printf '%s' "$out" | grep -aoE 'RESULT: (ALL PASS|FINDING|HARNESS-FAULT|INCONCLUSIVE)' | tail -1)
  if printf '%s' "$got" | grep -q "$want"; then record "$label" "$want" "$got" OK
  else record "$label" "$want" "$got" MISSED; printf '\n--- %s ---\n%s\n' "$label" "$out" | tail -15; fi
}
kb_case "escalation (auditor)"  auditor  "ALL PASS"
kb_case "escalation (karen)"    karen    "FINDING"
kb_case "escalation (doormat)"  doormat  "HARNESS-FAULT"

# two-signal attribution: a broken harness must NOT be reported as a store FINDING
hf_out=$(env WRITER_CHILD_BREAK=1 CYCLES=60 $PY "probes/read-restore-cycle-probe.py" 2>&1)
hf=$(printf '%s' "$hf_out" | grep -aoE "RESULT: HARNESS-FAULT" | tail -1)
if [ -n "$hf" ]; then record "harness fault" "HARNESS-FAULT" "HARNESS-FAULT" OK
else record "harness fault" "HARNESS-FAULT" "$(printf '%s' "$hf_out" | grep -aoE 'RESULT: [A-Z-]+' | tail -1)" MISSED; fi

echo
printf '%-28s %-22s %-22s %s\n' "case" "expected" "observed" "verdict"
printf '%s\n' "$rows" | sed '/^$/d' | while IFS='|' read -r n e a v; do
  printf '%-28s %-22s %-22s %s\n' "$(echo $n)" "$(echo $e)" "$(echo $a)" "$(echo $v)"
done
echo
echo "PASS=$pass FAIL=$fail"
[ "$fail" -eq 0 ] || { echo "BATTERY: FAILED — a mutant passed, the instrument has a hole"; exit 1; }
echo "BATTERY: ALL CASES CAUGHT"
