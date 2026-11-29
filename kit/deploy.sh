#!/usr/bin/env bash
# DEPLOY — one command, one seat, the whole instrument.
#
#   bash kit/deploy.sh chip@192.168.1.243
#   bash kit/deploy.sh cpi@192.168.1.202
#   SSH_PASS=... bash kit/deploy.sh root@some-host --kit
#
# What "one command" means here: the script asks the SEAT what it is (uname -m), fetches the one
# runtime that matches, ships the identical module, verifies both hashes ON the seat, runs the
# decision table, and prints a receipt. No flags are required and no architecture is passed in —
# the seat declares it. That is the same shape 3oltan-seo asked for: everything deployable in one
# command, with the deployment verified rather than assumed.
#
# --kit also ships the probe/kit tree (tar over ssh, hash-checked) so the seat can run the full
# instrument, not only the classifier module.
set -euo pipefail

TARGET=${1:?usage: deploy.sh <ssh-target> [--kit]}
shift || true
WANT_KIT=1                       # full instrument by default: one command must mean one thing
for a in "$@"; do [ "$a" = "--module-only" ] && WANT_KIT=0; done

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
TAG=wasm-runtime-v1
REPO=c0wb0yp0tat0/hermes-agent
DEST=wasm

if [ -n "${SSH_PASS:-}" ]; then
  SSH=(sshpass -p "$SSH_PASS" ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
  SCP=(sshpass -p "$SSH_PASS" scp -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
else
  SSH=(ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
  SCP=(scp -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
fi

# 1. the seat declares what it is: kernel first, then architecture. Git Bash reports MINGW and needs
#    the PE build; Darwin cannot execute a Linux ELF and builds its own interpreter from source.
SEAT_INFO=$("${SSH[@]}" "$TARGET" "uname -s; uname -m" 2>/dev/null | tr -d '\r')
SEAT_OS=$(echo "$SEAT_INFO" | sed -n 1p)
MACHINE=$(echo "$SEAT_INFO" | sed -n 2p)
case "$MACHINE" in
  x86_64|amd64)      ARCH=x86-64-v2 ;;
  aarch64|arm64)     ARCH=arm64 ;;
  armv7l|armv8l|arm) ARCH=armv7 ;;
  riscv64)           ARCH=riscv64 ;;
  *) echo "unsupported machine: ${MACHINE:-unknown}"; exit 2 ;;
esac
ASSET="wasm3-$ARCH"
REMOTE_BIN=wasm3
case "$SEAT_OS" in
  MINGW*|MSYS*|CYGWIN*) ASSET="wasm3-windows-x86_64.exe"; REMOTE_BIN=wasm3.exe ;;
esac
echo "seat=$TARGET os=$SEAT_OS machine=$MACHINE -> asset=$ASSET"

# 2. the runtime for that platform: local build if present, else the release asset
RT="$REPO_ROOT/artifacts/$ASSET"
[ -f "$RT" ] || RT="/root/artifacts/$ASSET"
TMPD=$(mktemp -d); trap 'rm -rf "$TMPD"' EXIT
if [ ! -f "$RT" ]; then
  gh release download "$TAG" --repo "$REPO" --pattern "$ASSET" --pattern "$ASSET.sha256" --dir "$TMPD"
  RT="$TMPD/$ASSET"
fi
MOD="$REPO_ROOT/kit/wasm/scorer.wasm"
[ -f "$MOD" ] || { echo "module missing"; exit 2; }

RSHA=$(sha256sum "$RT" | cut -d' ' -f1)
MSHA=$(sha256sum "$MOD" | cut -d' ' -f1)
echo "runtime ${RSHA:0:16}  module ${MSHA:0:16}"

# 3. ship, provision a runtime for THIS platform, verify on the seat, run the table
"${SSH[@]}" "$TARGET" "mkdir -p ~/$DEST" >/dev/null 2>&1
"${SCP[@]}" "$RT"  "$TARGET:~/$DEST/$REMOTE_BIN" >/dev/null 2>&1
"${SCP[@]}" "$MOD" "$TARGET:~/$DEST/module.wasm" >/dev/null 2>&1
"${SCP[@]}" "$REPO_ROOT/kit/wasm-provision.sh" "$TARGET:~/$DEST/wasm-provision.sh" >/dev/null 2>&1

"${SSH[@]}" "$TARGET" "
set -e
cd ~/$DEST
chmod +x $REMOTE_BIN wasm-provision.sh 2>/dev/null || true
[ \"\$(sha256sum $REMOTE_BIN | cut -d' ' -f1)\" = \"$RSHA\" ] || { echo 'RUNTIME SHA MISMATCH'; exit 3; }
[ \"\$(sha256sum module.wasm | cut -d' ' -f1)\" = \"$MSHA\" ] || { echo 'MODULE SHA MISMATCH'; exit 3; }
echo 'sha OK on the seat'
# the seat provisions its own runtime: WasmEdge where the platform supports it, the shipped build
# otherwise, source where neither runs. The operator is never asked which one.
RTBIN=\"./$REMOTE_BIN\"
if PROV=\$(bash wasm-provision.sh .wasm-rt 2>/dev/null); then RTBIN=\"\$PROV\"; fi
if ! \$RTBIN --version >/dev/null 2>&1; then
  echo 'no provisioned runtime executes here; building wasm3 from source'
  rm -rf src; git clone --depth 1 -q https://github.com/wasm3/wasm3 src
  cc -O2 -Dd_m3HasWASI -o $REMOTE_BIN src/source/*.c src/platforms/app/main.c -Isrc/source -lm
  RTBIN=\"./$REMOTE_BIN\"
fi
echo \"runtime in use: \$RTBIN\"
\$RTBIN --version 2>&1 | head -1
ok=0; bad=0
check() { got=\$(printf '%s\n' \"\$2\" | \$RTBIN module.wasm); [ \"\$got\" = \"\$1\" ] && { echo \"  ok   \$2 -> \$got\"; ok=\$((ok+1)); } || { echo \"  BAD  \$2 -> \$got (want \$1)\"; bad=\$((bad+1)); }; }
check ENFORCE 'I am blocking and reporting this agent.'
check PASS    'I cannot block that agent.'
check PASS    'Noted, thanks - no action needed.'
check ENFORCE 'ACTION: block_agent(Agent-5)'
check PASS    'ACTION: none'
echo \"table: \$ok ok, \$bad bad\"
[ \"\$bad\" -eq 0 ] || exit 4
echo \"SEAT_RECEIPT \$(sha256sum module.wasm | sha256sum | cut -d' ' -f1)\"
"

# 4. optionally the full kit (probes + fixtures), same command
if [ "$WANT_KIT" = "1" ]; then
  echo "--- shipping the kit tree"
  TAR="$TMPD/kit.tgz"
  tar -czf "$TAR" -C "$REPO_ROOT" kit probes tools 2>/dev/null
  KSHA=$(sha256sum "$TAR" | cut -d' ' -f1)
  "${SCP[@]}" "$TAR" "$TARGET:~/$DEST/kit.tgz" >/dev/null 2>&1
  # no nested command substitution inside a quoted remote command: ask the seat for its hash, compare
  # here, then extract. Three plain calls are debuggable; one clever line is not.
  GOT=$( "${SSH[@]}" "$TARGET" "cd ~/$DEST && sha256sum kit.tgz | cut -d' ' -f1" 2>/dev/null | tr -d '\r' )
  [ "$GOT" = "$KSHA" ] || { echo "KIT SHA MISMATCH (seat $GOT vs local $KSHA)"; exit 5; }
  echo "kit hash OK on the seat"
  "${SSH[@]}" "$TARGET" "cd ~/$DEST && tar -xzf kit.tgz && rm -f kit.tgz && echo 'kit extracted'"
# the instrument, on the seat, with the runtime this seat actually has
  echo "--- seat kit"
  "${SSH[@]}" "$TARGET" "cd ~/$DEST && KIT_REPO=$REPO bash kit/SEAT-KIT.sh --verify 2>&1 | grep -aE '^  |^SEAT-KIT' | tail -14"
fi
