#!/usr/bin/env python3
"""receipt-audit — every job that says success must show a receipt.

Reads one workflow run's job logs (already downloaded to a directory) and checks
each successful job for at least one receipt token. A job that concluded success
while printing none is a FAILURE of delivery, whatever its conclusion says.

Usage:
    python3 kit/receipt-audit.py --logs DIR [--json]

Expected layout: DIR/<job-name>.log, one file per job.

Exit: 0 = every successful job carries a receipt; 1 = at least one does not.
"""
import argparse
import json
import re
import sys
from pathlib import Path

TOKENS = [
    re.compile(r"RECEIPT_SHA256:\s*[0-9a-f]{64}"),
    re.compile(r"DELTA_RECEIPT_SHA256:\s*[0-9a-f]{64}"),
    re.compile(r"BATTERY: ALL CASES CAUGHT"),
    re.compile(r"CALLED-OK"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    d = Path(args.logs)
    rows = []
    for log in sorted(d.glob("*.log")):
        body = log.read_text(encoding="utf-8", errors="replace")
        hits = [t.pattern for t in TOKENS if t.search(body)]
        rows.append({"job": log.stem, "receipts": len(hits), "ok": bool(hits)})
    bad = [r for r in rows if not r["ok"]]
    if args.json:
        print(json.dumps({"jobs": rows, "missing": [r["job"] for r in bad]}, indent=2))
    else:
        print("%-40s %8s  verdict" % ("job", "receipts"))
        for r in rows:
            print(f"{r['job'][:40]:40} {r['receipts']:>8}  {'OK' if r['ok'] else 'NO RECEIPT'}")
        print()
        print(f"jobs={len(rows)} without_receipt={len(bad)}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
