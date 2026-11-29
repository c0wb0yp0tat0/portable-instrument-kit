#!/usr/bin/env bash
# LAB-REPORT — one receipt for the whole lab.
#
#   kit/lab-report.sh
#   LAB_SEATS="chip@192.168.1.243 cpi@192.168.1.202" kit/lab-report.sh
#
# Each seat prints ONE marker line ("PROFILE {…}"); the controller assembles the JSON with a parser
# instead of string surgery. Seats that do not answer are recorded as unreachable — never omitted,
# because an absent seat must not read as a passing one.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
SEATS=${LAB_SEATS:-"chip@192.168.1.243 cpi@192.168.1.202"}
OUT=${LAB_REPORT_OUT:-$ROOT/kit/receipts/lab-report.json}
mkdir -p "$(dirname "$OUT")"

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
for s in $SEATS; do
    host=${s%%@*}
    # one line per record: base64 keeps a payload from ever splitting a record
    raw=$(sshpass -p "$host" ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no \
            -o UserKnownHostsFile=/dev/null "$s" \
            "cd ~/lab-kit 2>/dev/null && printf 'PROFILE %s\n' \"\$(bash kit/seat-profile.sh --json 2>/dev/null | base64 -w0)\"; \
             printf 'RECEIPT %s\n' \"\$(cat ~/lab-kit/kit/receipts/\$(hostname).json 2>/dev/null | tr -d '\n' | grep -o '\"seat_receipt_sha256\": *\"[0-9a-f]*\"' | grep -o '[0-9a-f]\{64\}' | head -1)\"" 2>/dev/null)
    if ! printf '%s' "$raw" | grep -q '^PROFILE '; then
        printf '%s\t%s\t\n' "$s" "" >> "$TMP"
        echo "UNREACHABLE  $s" >&2
        continue
    fi
    prof_b64=$(printf '%s\n' "$raw" | sed -n 's/^PROFILE //p' | head -1)
    receipt=$(printf '%s\n' "$raw" | sed -n 's/^RECEIPT //p' | head -1)
    printf '%s\t%s\t%s\n' "$s" "$prof_b64" "$receipt" >> "$TMP"
    echo "REACHABLE    $s  receipt=${receipt:-none}" >&2
done

python3 - "$TMP" "$OUT" <<'PY'
import base64, datetime, hashlib, json, sys
tmp, out = sys.argv[1], sys.argv[2]
seats = []
for line in open(tmp, encoding="utf-8", errors="replace"):
    seat, _, rest = line.rstrip("\n").partition("\t")
    b64, _, receipt = rest.partition("\t")
    prof = None
    if b64:
        try:
            prof = json.loads(base64.b64decode(b64).decode("utf-8"))
        except Exception as e:
            prof = {"parse_error": str(e)[:80]}
    seats.append({"seat": seat, "reachable": prof is not None,
                  "profile": prof, "seat_receipt": receipt or None})
body = {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seats": seats}
open(out, "w").write(json.dumps(body, indent=2) + "\n")
print("LAB_RECEIPT_SHA256:", hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())
print("wrote", out)
print(json.dumps([{"seat": s["seat"], "reachable": s["reachable"],
                   "class": (s["profile"] or {}).get("class"),
                   "arch": (s["profile"] or {}).get("arch")} for s in seats]))
PY
