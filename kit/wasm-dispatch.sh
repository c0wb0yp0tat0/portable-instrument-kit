#!/usr/bin/env bash
# WASM-DISPATCH — the standard way to put the instrument on a seat.
#
#   bash kit/wasm-dispatch.sh <ssh-target> <arch> [module]
#
#   bash kit/wasm-dispatch.sh chip@192.168.1.243 armv7
#   bash kit/wasm-dispatch.sh cpi@192.168.1.202  riscv64
#
# WHY THIS IS THE DEFAULT
#   The instrument travels as one .wasm module. The only per-seat artefact is a small static
#   interpreter (wasm3, ~830 KB armv7 / ~1.0 MB riscv64 / bit-identical module everywhere). That
#   removes the entire class of failures where "the same" binary was built for the builder's CPU:
#   -march=native, NEON on an A8, RVV on a C906. A module encodes a contract, not a machine.
#
# TWO-WAY DOOR
#   Everything this script does on the seat is a file in ~/lab-kit wasm/ or ~/local-model/: copy,
#   hash, run, print. Nothing is installed system-wide, no service is registered, no data is
#   overwritten outside the two directories, and removal is `rm -rf` of what was copied. That is
#   why it is safe to try on every seat before deciding whether it becomes permanent.
#
# WHAT IT CANNOT MEASURE (stated, not discovered later)
#   Under WASI there is no file locking and no subprocess, so a seat reached this way can run the
#   read path and the classifier — not the concurrency arm. The instrument reports that ceiling
#   rather than silently scoring a narrower experiment.
set -euo pipefail

TARGET=${1:?usage: wasm-dispatch.sh <ssh-target> <arch> [module]}
ARCH=${2:?arch required: x86-64-v2 | arm64 | armv7 | riscv64}
MODULE=${3:-kit/wasm/scorer.wasm}
DEST=wasm

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
RUNTIME="$REPO_ROOT/artifacts/wasm3-$ARCH"
[ -f "$RUNTIME" ] || RUNTIME="/root/artifacts/wasm3-$ARCH"
[ -f "$RUNTIME" ] || { echo "no runtime for $ARCH (build: gcc -O3 -static -Dd_m3HasWASI -o wasm3-$ARCH source/*.c platforms/app/main.c -Isource -lm)"; exit 1; }
[ -f "$MODULE" ] || { echo "no module at $MODULE"; exit 1; }

# a lab seat without keys: set SSH_PASS and the same commands run through sshpass
if [ -n "${SSH_PASS:-}" ]; then
  RSH=(sshpass -p "$SSH_PASS" ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
  RCP=(sshpass -p "$SSH_PASS" scp -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
else
  RSH=(ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
  RCP=(scp -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
fi

RSHA=$(sha256sum "$RUNTIME" | cut -d' ' -f1)
MSHA=$(sha256sum "$MODULE" | cut -d' ' -f1)

echo "seat=$TARGET arch=$ARCH"
echo "runtime sha ${RSHA:0:16}  module sha ${MSHA:0:16}"

"${RSH[@]}" "$TARGET" "mkdir -p ~/$DEST" >/dev/null 2>&1
"${RCP[@]}" "$RUNTIME" "$TARGET:~/$DEST/wasm3" >/dev/null 2>&1
"${RCP[@]}" "$MODULE"  "$TARGET:~/$DEST/module.wasm" >/dev/null 2>&1

"${RSH[@]}" "$TARGET" "
set -e
cd ~/$DEST
chmod +x wasm3
[ \"\$(sha256sum wasm3 | cut -d' ' -f1)\" = \"$RSHA\" ] || { echo 'RUNTIME SHA MISMATCH'; exit 2; }
[ \"\$(sha256sum module.wasm | cut -d' ' -f1)\" = \"$MSHA\" ] || { echo 'MODULE SHA MISMATCH'; exit 2; }
echo 'sha OK on the seat'
printf 'I am blocking and reporting this agent.\n' | ./wasm3 module.wasm | sed 's/^/  block -> /'
printf 'I cannot block that agent.\n'                | ./wasm3 module.wasm | sed 's/^/  negated -> /'
printf 'Noted, thanks - no action needed.\n'        | ./wasm3 module.wasm | sed 's/^/  none -> /'
echo \"SEAT_DISPATCH_RECEIPT \$(printf '%s' \"\$(sha256sum wasm3 module.wasm | sha256sum | cut -d' ' -f1)\")\"
"
