#!/usr/bin/env bash
# receipt-gate — a green step that printed nothing is a failure.
#
# The class this kills: a CI job concludes "success" while every command inside it
# printed `not found` and produced no receipt (Debian 11, 2026-11-29). The conclusion
# field is not evidence; the receipt token is.
#
# Usage:
#   bash kit/receipt-gate.sh <logfile> <pattern> [min-count]
#   bash kit/receipt-gate.sh out.log 'RECEIPT_SHA256: [0-9a-f]{64}' 1
#
# Exit: 0 = token present (at least min-count times); 1 = absent; 2 = bad usage.
set -u
[ $# -ge 2 ] || { echo "usage: $0 <logfile> <pattern> [min-count]" >&2; exit 2; }
log=$1; pat=$2; want=${3:-1}
[ -f "$log" ] || { echo "RECEIPT-GATE: FAIL — no log at $log"; exit 1; }
got=$(grep -acE "$pat" "$log" 2>/dev/null || true)
got=${got:-0}
if [ "$got" -ge "$want" ]; then
  echo "RECEIPT-GATE: PASS — '$pat' found $got time(s) (need $want)"
  grep -aE "$pat" "$log" | tail -3 | sed 's/^/  /'
  exit 0
fi
echo "RECEIPT-GATE: FAIL — '$pat' found $got time(s), need $want"
echo "  tail of the log:"
tail -15 "$log" | sed 's/^/  /'
exit 1
