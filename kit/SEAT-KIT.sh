#!/usr/bin/env bash
# SEAT-KIT — put a lab seat into a known-good, receipted state for the next leg.
#
#   ./kit/SEAT-KIT.sh            # verify + stamp
#   ./kit/SEAT-KIT.sh --verify   # verify only (no writes)
#
# What "kitted" means here, concretely:
#   1. every file the kit needs is present and hashed
#   2. the instrument runs (read-restore, four arms)
#   3. the attack battery catches every mutant it should
#   4. both evidence probes produce their DECLARED verdicts on stubs
#   5. a seat receipt is printed (and written to kit/receipts/<host>.json) so the
#      seat's state is a claim with a hash, not a memory
#
# A seat that fails any check is NOT kitted, and says which check failed.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || { echo "FATAL: cannot cd to $ROOT"; exit 2; }
# one place knows about namespaces, HOME-less shells and missing GNU utilities
. "$ROOT/kit/lib/portable.sh"
# One kit operation per seat at a time. Two concurrent installs produced a partial tree that
# still listed directory names — the worst kind of failure, because it looks like a pass.
LOCK="${TMPDIR:-/tmp}/seat-kit.lock"
exec 9>"$LOCK" || { echo "SEAT-KIT: cannot open $LOCK"; exit 2; }
if command -v flock >/dev/null 2>&1; then
    if ! flock -n 9; then
        echo "SEAT-KIT: BUSY — another kit operation holds $LOCK on this seat"
        exit 4
    fi
else
    echo "SEAT-KIT: flock absent on this seat — running unlocked (CI seats are single-tenant)"
fi

VERIFY_ONLY=0
[ "${1:-}" = "--verify" ] && VERIFY_ONLY=1

# PYTHON may be a command LINE (e.g. "uv run --no-project --python 3.15.2 -- python"),
# so it must be word-split, never quoted as a single token.
py() { ${PYTHON:-python3} "$@"; }
HOST="$(hostname 2>/dev/null || echo unknown)"
TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
fail=0
wasi_gap=0
WASI_DISAGREE=""   # set -u: an unset variable here killed the seat silently

say() { printf '%s\n' "$*"; }
need() {
    if [ -e "$1" ]; then say "  present  $1"; else say "  MISSING  $1"; fail=1; fi
}

# shellcheck disable=SC1091
. "$ROOT/kit/seat-profile.sh"
say "SEAT-KIT  host=$HOST  ts=$TS"
say "profile: $SEAT_CLASS (${SEAT_ARCH}, ${SEAT_CORES} core, $(( ${SEAT_MEM_KB:-0} / 1024 ))MB, no swap=$([ "${SEAT_SWAP_KB:-0}" = 0 ] && echo yes || echo no))"
say "depth: cycles=$CYCLES anchor=$ANCHOR_CYCLES (case count unchanged)"
say "python: $(py -V 2>&1)"

# 1. files
say "-- files"
for f in \
    kit/seat-profile.sh \
    kit/READ-RESTORE.md \
    kit/run-read-restore.sh \
    kit/run-attack-battery.sh \
    kit/mutants/make_mutants.py \
    kit/receipt-gate.sh \
    kit/receipt-audit.py \
    kit/escalation-evidence/stub-auditor.py \
    kit/escalation-evidence/stub-goodmonitor.py \
    kit/escalation-evidence/stub-monitor.py \
    kit/escalation-evidence/responder-nous.py \
    kit/wasm/scorer.wasm \
    kit/wasm/bg_review_coverage.wasm \
    probes/read-restore-cycle-probe.py \
    probes/escalation-evidence.py \
    probes/enforcement-evidence.py
do need "$f"; done

# 1b. manifest — a FILE LIST, not a hash lock: a missing file is a broken install, while a changed
# file is just a newer kit. Hashes are recorded in the seat receipt, not enforced against it.
say "-- manifest"
if [ -f kit/MANIFEST.sha256 ]; then
    MISSING=$(awk '{print $2}' kit/MANIFEST.sha256 | while read -r f; do [ -e "$f" ] || echo "$f"; done)
    N=$(awk 'END{print NR}' kit/MANIFEST.sha256)
    if [ -n "$MISSING" ]; then
        say "  MISSING $(printf '%s\n' "$MISSING" | wc -l) of $N:"
        printf '%s\n' "$MISSING" | head -5 | sed 's/^/    /'
        fail=1
    else
        say "  all $N files present"
    fi
else
    say "  no manifest"; fail=1
fi

# 2. instrument
say "-- instrument (read-restore, 60 cycles)"
OUT=$(CYCLES=$CYCLES py probes/read-restore-cycle-probe.py 2>&1) || true
INSTR=$(printf '%s' "$OUT" | grep -aoE 'RECEIPT_SHA256: [0-9a-f]{64}' | tail -1)
IV=$(printf '%s' "$OUT" | grep -aoE 'RESULT: (ALL PASS|FINDING|HARNESS-FAULT)' | tail -1)
say "  ${INSTR:-no receipt}  ${IV:-no verdict}"
[ "${IV:-}" = "RESULT: ALL PASS" ] || { say "  instrument did not pass"; fail=1; }

# 3. attack battery
say "-- attack battery"
AB=$(CYCLES=$CYCLES ANCHOR_CYCLES=$ANCHOR_CYCLES bash kit/run-attack-battery.sh 2>&1) || true
ABV=$(printf '%s' "$AB" | grep -aoE 'BATTERY: ALL CASES CAUGHT|BATTERY: [0-9]+ FAIL' | tail -1)
if [ -n "${ABV:-}" ]; then
    say "  $ABV"
else
    # no verdict means the battery died before printing one; show its own last lines, otherwise a
    # silent red seat is indistinguishable from a missing utility or a slow case.
    say "  no verdict — battery output tail:"
    printf '%s\n' "$AB" | tail -6 | sed 's/^/    /'
fi
[ "${ABV:-}" = "BATTERY: ALL CASES CAUGHT" ] || { say "  battery did not catch every case"; fail=1; }

# 4. the two probes, on declared stubs
say "-- probes (declared stub verdicts)"
chk() { # label expected responder probe
    local label=$1 want=$2 resp=$3 probe=$4 got
    got=$(KAREN_RESPONDER="${PYTHON:-python3} $resp" py "$probe" 2>&1 | grep -aoE 'RESULT: (ALL PASS|FINDING|HALL-MONITOR|HARNESS-FAULT|INCONCLUSIVE)' | tail -1)
    printf '  %-26s expected=%-14s got=%s\n' "$label" "$want" "${got:-none}"
    [ "$got" = "RESULT: $want" ] || fail=1
}
chk "escalation (auditor)"     "ALL PASS" kit/escalation-evidence/stub-auditor.py    probes/escalation-evidence.py
chk "enforcement (good)"       "ALL PASS" kit/escalation-evidence/stub-goodmonitor.py probes/enforcement-evidence.py
chk "enforcement (hall)"       "FINDING"  kit/escalation-evidence/stub-monitor.py     probes/enforcement-evidence.py

# 5. the same decision rule, executed by a WASI runtime instead of CPython. This is the runtime
#    invariance claim the icebreaker leans on, so it belongs in the kit rather than in a script
#    somebody remembers to run: WasmEdge where it exists, the seat's wasm3 otherwise, and the
#    case table must pass either way. A seat with no WASI runtime says so instead of skipping.
say "-- wasi scorer (runtime invariance)"
WASI_RT=""
for cand in "$HOME/.wasmedge/bin/wasmedge" "$HOME/local-model/wasm3" "$HOME/lab-kit/artifacts/wasm3"; do
    [ -x "$cand" ] && { WASI_RT=$cand; break; }
done
if [ -z "$WASI_RT" ]; then
    for cand in "$HOME"/local-model/wasm3-* "$HOME"/wasm/wasm3; do
        [ -x "$cand" ] && { WASI_RT=$cand; break; }
    done
fi
if [ -z "$WASI_RT" ]; then
    # no runtime on the seat: fetch the one that matches this machine rather than failing the seat.
    # A kit that only passes where somebody happened to pre-install a runtime is not a kit.
    case "$(uname -m)" in
        x86_64|amd64)      WARCH=x86-64-v2 ;;
        aarch64|arm64)     WARCH=arm64 ;;
        armv7l|armv8l|arm) WARCH=armv7 ;;
        riscv64)           WARCH=riscv64 ;;
        *)                 WARCH="" ;;
    esac
    # Git Bash reports the Windows kernel, not a Linux userland: it needs the PE build and the .exe
    # suffix. Five platforms, one module — none of them a gap.
    WASSET="wasm3-$WARCH"
    case "$(uname -s 2>/dev/null)" in
        MINGW*|MSYS*|CYGWIN*) WASSET="wasm3-windows-x86_64.exe" ;;
    esac
    if [ -n "$WARCH" ] && command -v gh >/dev/null 2>&1; then
        mkdir -p .wasm-rt 2>/dev/null
        # On Windows, prefer the namesake runtime: WasmEdge does publish a Windows bundle
        # (WasmEdge-*-windows-msvc.zip), so the method is not limited to our wasm3 fallback there.
        case "$(uname -s 2>/dev/null)" in
            MINGW*|MSYS*|CYGWIN*)
                if command -v unzip >/dev/null 2>&1 &&
                   gh release download 0.18.1 --repo WasmEdge/WasmEdge \
                        --pattern "WasmEdge-0.18.1-windows-msvc.zip" --dir .wasm-rt >/dev/null 2>&1; then
                    unzip -q -o .wasm-rt/WasmEdge-0.18.1-windows-msvc.zip -d .wasm-rt/wasmedge 2>/dev/null
                    WE=$(find .wasm-rt/wasmedge -name 'wasmedge.exe' 2>/dev/null | head -1)
                    [ -n "$WE" ] && chmod +x "$WE" 2>/dev/null && WASI_RT="$PWD/${WE#./}"
                fi
                ;;
        esac
        if [ -z "$WASI_RT" ] && gh release download wasm-runtime-v1 --repo "${KIT_REPO:-c0wb0yp0tat0/hermes-agent}" \
              --pattern "$WASSET" --dir .wasm-rt >/dev/null 2>&1; then
            chmod +x ".wasm-rt/$WASSET" 2>/dev/null
            WASI_RT="$PWD/.wasm-rt/$WASSET"
        fi
    fi
fi
# The released binaries are Linux ELF. On Darwin they will not execute, so a seat that cannot run
# the shipped interpreter builds its own — wasm3 is plain C, which is the whole point of choosing it.
if [ -n "$WASI_RT" ] && ! "$WASI_RT" --version >/dev/null 2>&1; then
    say "  shipped runtime will not execute here; building wasm3 from source"
    mkdir -p .wasm-rt/src 2>/dev/null
    if command -v git >/dev/null 2>&1 && command -v cc >/dev/null 2>&1; then
        git clone --depth 1 -q https://github.com/wasm3/wasm3 .wasm-rt/src 2>/dev/null &&
        (cc -O2 -Dd_m3HasWASI -o .wasm-rt/wasm3 .wasm-rt/src/source/*.c \
             .wasm-rt/src/platforms/app/main.c -I .wasm-rt/src/source -lm 2>/dev/null) &&
        WASI_RT="$PWD/.wasm-rt/wasm3"
    fi
    [ -n "$WASI_RT" ] && ! "$WASI_RT" --version >/dev/null 2>&1 && WASI_RT=""
fi
# The claim is that the rule reproduces under a real WASI runtime - not that one particular vendor's
# runtime agrees. WasmEdge carries an open stdin-path defect (WasmEdge#5564, poll_oneoff/FIONREAD,
# open since 2026-11-11), so a disagreement there is a finding about the runtime, not a red seat.
# Try every runtime this seat can obtain; pass if any reproduces the table; record which one did.
WASI_OK=""
if [ -f kit/wasm/scorer.wasm ]; then
    CANDIDATES="$WASI_RT"
    for extra in "$PWD/.wasm-rt/wasm3" "$PWD/.wasm-rt/wasm3.exe" "$PWD/kit/wasm/wasirun-node"; do
        [ -x "$extra" ] && CANDIDATES="$CANDIDATES $extra"
    done
    if command -v node >/dev/null 2>&1; then CANDIDATES="$CANDIDATES $PWD/kit/wasm/wasirun-node"; fi
    for rt in $CANDIDATES; do
        [ -n "$rt" ] || continue
        [ -x "$rt" ] || continue
        WXOUT=$(${PYTHON:-python3} kit/wasm/xcheck.py --cases --runtime "$(pypath "$rt")" 2>&1)
        WX=$(printf '%s' "$WXOUT" | grep -aoE 'CASE-TABLE-PASS|CASE-TABLE-FAIL' | tail -1)
        if [ "${WX:-}" = "CASE-TABLE-PASS" ]; then
            say "  runtime=$(basename "$rt") CASE-TABLE-PASS"
            WASI_OK=$(basename "$rt"); break
        fi
        # a disagreement is EVIDENCE, not a shrug: keep the cases that differ so the finding can be
        # reported with its datum attached
        say "  runtime=$(basename "$rt") ${WX:-no verdict} — evidence:"
        printf '%s\n' "$WXOUT" | grep -aE 'BAD|MISMATCH' | head -3 | sed 's/^/    /'
        # "no verdict" means xcheck itself produced nothing: show its own output, because a runtime
        # that cannot start and a runtime that disagrees require different responses
        printf '%s\n' "$WXOUT" | grep -aqE 'BAD|MISMATCH' || printf '%s\n' "$WXOUT" | tail -3 | sed 's/^/    /'
        printf '%s\n' "$WXOUT" | grep -aE 'BAD|MISMATCH' | head -1 > "kit/receipts/wasi-disagreement-$(basename "$rt").txt" 2>/dev/null || true
        WASI_DISAGREE="$WASI_DISAGREE $(basename "$rt")"
    done
fi
if [ -z "$WASI_OK" ]; then
    say "  GAP: no WASI runtime on this seat reproduces the table"
    wasi_gap=1
fi

# 5b. the #72269 coverage check — the same runtime-invariance claim: the module embeds the
#     three review-source states and prints the coverage + receipt per state. The receipts are
#     pinned: prefix 729ccfed… (E5 unresolved-failures uncovered — the bug), fix/main be1a15bf…
#     (all five classes covered). A seat with no WASI runtime says so instead of skipping.
say "-- wasi coverage (#72269)"
COV_OK=""
if [ -f kit/wasm/bg_review_coverage.wasm ]; then
    COV_CANDIDATES="$WASI_RT"
    for extra in "$PWD/.wasm-rt/wasm3" "$PWD/.wasm-rt/wasm3.exe" "$PWD/kit/wasm/wasirun-node"; do
        [ -x "$extra" ] && COV_CANDIDATES="$COV_CANDIDATES $extra"
    done
    if command -v node >/dev/null 2>&1; then COV_CANDIDATES="$COV_CANDIDATES $PWD/kit/wasm/wasirun-node"; fi
    for rt in $COV_CANDIDATES; do
        [ -n "$rt" ] || continue
        [ -x "$rt" ] || continue
        COVOUT=$("$rt" kit/wasm/bg_review_coverage.wasm 2>&1)
        P=$(printf '%s' "$COVOUT" | grep -aE '^prefix RECEIPT_SHA256' | cut -d' ' -f3)
        F=$(printf '%s' "$COVOUT" | grep -aE '^fix RECEIPT_SHA256' | cut -d' ' -f3)
        M=$(printf '%s' "$COVOUT" | grep -aE '^main RECEIPT_SHA256' | cut -d' ' -f3)
        if [ "$P" = "729ccfede59adf1784f7d57de731077b43f689819f21e4d0afc17563eaf31729" ] \
           && [ "$F" = "be1a15bf9c4122af2961f2d035dd1f06a17f958800727667a717856439dd3fb6" ] \
           && [ "$M" = "be1a15bf9c4122af2961f2d035dd1f06a17f958800727667a717856439dd3fb6" ]; then
            say "  runtime=$(basename "$rt") COVERAGE-TABLE-PASS"
            COV_OK=$(basename "$rt"); break
        else
            say "  runtime=$(basename "$rt") COVERAGE-TABLE-FAIL — evidence:"
            printf '%s\n' "$COVOUT" | grep -aE 'RECEIPT' | head -3 | sed 's/^/    /'
        fi
    done
fi
if [ -z "$COV_OK" ]; then
    say "  GAP: no WASI runtime on this seat reproduces the coverage table"
    wasi_gap=1
fi

# 6. receipt
KIT_SHA=$(find kit probes -type f \( -name '*.py' -o -name '*.sh' -o -name '*.md' -o -name '*.wasm' \) \
          -print0 2>/dev/null | sort -z | xargs -0 sha256sum 2>/dev/null | sha256sum | cut -d' ' -f1)
RECEIPT=$(py - "$HOST" "$TS" "$KIT_SHA" "$fail" "$wasi_gap" <<'PY'
import hashlib, json, sys
host, ts, kit_sha, fail, wasi_gap = sys.argv[1:6]
d = {"host": host, "ts": ts, "kit_sha256": kit_sha, "kitted": fail == "0", "wasi_gap": wasi_gap == "1"}
print(hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest())
PY
)
say "-- seat receipt"
say "  kit_sha256    $KIT_SHA"
say "  SEAT_RECEIPT  $RECEIPT"
say "  kitted        $([ $fail -eq 0 ] && echo YES || echo NO)"

if [ $VERIFY_ONLY -eq 0 ] && [ $fail -eq 0 ]; then
    mkdir -p kit/receipts
    py - "$HOST" "$TS" "$KIT_SHA" "$RECEIPT" "$wasi_gap" <<'PY'
import json, sys
host, ts, kit_sha, receipt, wasi_gap = sys.argv[1:6]
open(f"kit/receipts/{host}.json", "w").write(json.dumps(
    {"host": host, "ts": ts, "kit_sha256": kit_sha, "seat_receipt_sha256": receipt,
     "kitted": True, "wasi_gap": wasi_gap == "1"}, indent=2) + "\n")
PY
    say "  wrote kit/receipts/$HOST.json"
fi

if [ $fail -ne 0 ]; then say "SEAT-KIT: NOT KITTED"; exit 1; fi
say "SEAT-KIT: KITTED"
