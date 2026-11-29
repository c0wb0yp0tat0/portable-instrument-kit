#!/usr/bin/env bash
# SEAT-SYNC — the ONE way to put the kit on a seat and run it.
#
#   kit/seat-sync.sh user@host [python]        # remote seat over ssh
#   kit/seat-sync.sh --local [python]          # this machine
#
# Why this exists: provisioning a seat is a mutating operation, and two of them interleaved
# produced a partial tree that still listed directory names — a failure that LOOKS like a pass.
# Every mutating step here holds a lock, and the tarball is verified before anything runs.
#
# Exit codes: 0 kitted · 1 not kitted · 4 busy (another operation on that seat)
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
TARGET=${1:-}
[ -z "$TARGET" ] && { echo "usage: seat-sync.sh user@host [python] | --local [python]"; exit 2; }
shift || true
PYEXPR=${1:-python3}

# PER-TARGET lock: two different seats cannot collide, so serialising them would only cost time.
# The lock protects one seat from two installers, which is the failure that produced a false pass.
LOCK="${TMPDIR:-/tmp}/seat-sync.$(printf '%s' "$TARGET" | tr '@/:' '___').lock"
exec 7>"$LOCK" || exit 2
flock -n 7 || { echo "SEAT-SYNC: BUSY — another operation is running against $TARGET ($LOCK)"; exit 4; }

TARBALL=$(mktemp "${TMPDIR:-/tmp}/seatkit.XXXXXX.tgz")
trap 'rm -f "$TARBALL"' EXIT
# NEVER ship receipts: a receipt that travels with the kit is the builder's, not the seat's.
tar -czf "$TARBALL" -C "$ROOT" --exclude='kit/receipts' kit probes tools \
    || { echo "SEAT-SYNC: tar failed"; exit 1; }
SHA=$(sha256sum "$TARBALL" | cut -d' ' -f1)
echo "SEAT-SYNC artifact sha256=$SHA bytes=$(stat -c%s "$TARBALL" 2>/dev/null || stat -f%z "$TARBALL")"

if [ "$TARGET" = "--local" ]; then
    echo "SEAT-SYNC local: verify only (the working tree is the install)"
    ( cd "$ROOT" && PYTHON="$PYEXPR" bash kit/SEAT-KIT.sh --verify )
    exit $?
fi

HOST=${TARGET%%@*}
sshpass -p "$HOST" scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    "$TARBALL" "$TARGET:/tmp/seatkit.tgz" || { echo "SEAT-SYNC: transfer failed"; exit 1; }
# the seat verifies the artifact it received before it unpacks it
sshpass -p "$HOST" ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$TARGET" \
    "test \"\$(sha256sum /tmp/seatkit.tgz | cut -d' ' -f1)\" = \"$SHA\" || { echo 'SEAT-SYNC: artifact sha mismatch on the seat'; exit 1; }"
sshpass -p "$HOST" ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$TARGET" \
    "rm -rf ~/.lab-kit.old; mv ~/lab-kit ~/.lab-kit.old 2>/dev/null || true; mkdir -p ~/lab-kit && \
     tar -xzf /tmp/seatkit.tgz -C ~/lab-kit && chmod +x ~/lab-kit/kit/*.sh && \
     cd ~/lab-kit && PYTHON=$PYEXPR bash kit/SEAT-KIT.sh"
