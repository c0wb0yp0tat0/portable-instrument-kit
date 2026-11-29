#!/usr/bin/env python3
"""uncertainty — the same instrument, repeated, reported with its spread (GUM, Type A).

A digest says the run was deterministic. It does not say how much the numbers inside it move when you
repeat the measurement. This runs the read-restore instrument N times and reports, for every numeric row:

    mean, sample standard deviation, min, max, and the relative spread

Type A uncertainty is the statistical part, measured here. Type B (judgement: scheduler noise, host load,
kernel version drift) is NOT measured; it must be named beside the table, and the tool prints a placeholder
line for it so a published receipt cannot quietly omit it.

Usage:
    python3 kit/uncertainty.py --repeats 5 --cycles 320
    python3 kit/uncertainty.py --repeats 5 --json

Exit: 0 if every repeat produced a receipt; 1 otherwise.
"""
import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROBE = HERE.parent / "probes" / "read-restore-cycle-probe.py"


def extract_rows(out: str):
    """The probe prints one indented JSON object, then RECEIPT_SHA256."""
    start = out.find("\n{\n")
    if start == -1:
        return None
    end = out.find("\nRECEIPT_SHA256:", start)
    if end == -1:
        end = out.rfind("\n}")
    blob = out[start + 1:end if end != -1 else len(out)]
    try:
        return json.loads(blob)
    except json.JSONDecodeError:
        return None


def numeric_leaves(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from numeric_leaves(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        yield prefix, float(obj)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--cycles", type=int, default=320)
    ap.add_argument("--python", default=os.environ.get("PYTHON", sys.executable))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    runs, receipts = [], []
    for i in range(args.repeats):
        env = dict(os.environ, CYCLES=str(args.cycles))
        proc = subprocess.run(f'{args.python} {PROBE}', shell=True, capture_output=True, text=True, env=env)
        rows = extract_rows(proc.stdout)
        rec = None
        for line in proc.stdout.splitlines():
            if line.startswith("RECEIPT_SHA256:"):
                rec = line.split(":", 1)[1].strip()
        if rows is None:
            print(f"repeat {i+1}: NO ROWS (rc={proc.returncode})", file=sys.stderr)
            print(proc.stdout[-500:], file=sys.stderr)
            continue
        runs.append(dict(numeric_leaves(rows)))
        receipts.append(rec)

    if not runs:
        print("no usable repeats", file=sys.stderr)
        return 1

    paths = sorted(set().union(*[set(r) for r in runs]))
    table = []
    for p in paths:
        vals = [r[p] for r in runs if p in r]
        if len(vals) < 2:
            continue
        mean = statistics.fmean(vals)
        sd = statistics.stdev(vals)
        table.append({"row": p, "n": len(vals), "mean": mean, "sd": sd,
                      "min": min(vals), "max": max(vals),
                      "rel_sd": (sd / mean) if mean else None})

    distinct_receipts = sorted({r for r in receipts if r})
    report = {
        "repeats": len(runs),
        "cycles": args.cycles,
        "receipts": distinct_receipts,
        "receipt_stable": len(distinct_receipts) == 1,
        "type_b": "NOT MEASURED — name the assumptions (scheduler noise, host load, kernel drift) beside this table",
        "rows": table,
    }
    digest = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()

    if args.json:
        report["budget_digest"] = digest
        print(json.dumps(report, indent=2))
    else:
        print(f"repeats {len(runs)}  cycles {args.cycles}  receipts {'stable' if report['receipt_stable'] else 'MOVED'}")
        print(f"{'row':38} {'n':>2} {'mean':>12} {'sd':>10} {'rel':>8}")
        for r in table:
            rel = f"{r['rel_sd']*100:.2f}%" if r["rel_sd"] is not None else "-"
            print(f"{r['row']:38} {r['n']:>2} {r['mean']:>12.4f} {r['sd']:>10.4f} {rel:>8}")
        print()
        print("Type B:", report["type_b"])
        print(f"BUDGET_DIGEST: {digest}")
    return 0 if report["receipt_stable"] else 1


if __name__ == "__main__":
    sys.exit(main())
