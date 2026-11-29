#!/usr/bin/env bash
# FLEET-HEALTH — the runners as an instrument.
#
#   bash kit/fleet-health.sh
#
# Why this exists: on 2026-11-29 a run's jobs died with "The operation was canceled" and the cause
# was invisible for hours. It was a self-hosted runner that had gone offline while holding a job.
# An unstable pool produces cancelled jobs that look like a platform mystery, so the pool's liveness
# has to be measured, printed and receipted like any other quantity — otherwise every downstream
# result carries an unmeasured risk.
#
# Verdict classes per seat:
#   IDLE      online, not busy          — can take work now
#   BUSY      online, running a job     — healthy, occupied
#   OFFLINE   registered but not connected — jobs assigned here will be cancelled
#   UNKNOWN   no runner record
set -u
: "${HOME:=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6)}"; : "${HOME:=/root}"
REPO=${KIT_REPO:-c0wb0yp0tat0/hermes-agent}

command -v gh >/dev/null 2>&1 || { echo "FLEET-HEALTH: gh absent"; exit 2; }

JSON=$(gh api "repos/$REPO/actions/runners" --paginate 2>/dev/null) || { echo "FLEET-HEALTH: cannot read runners"; exit 2; }

python3 - "$JSON" <<'PY'
import hashlib, json, sys
data = json.loads(sys.argv[1])
rows = []
for r in data.get("runners", []):
    labels = sorted(l["name"] for l in r.get("labels", []))
    status, busy = r.get("status"), r.get("busy")
    verdict = "OFFLINE" if status != "online" else ("BUSY" if busy else "IDLE")
    rows.append({"name": r.get("name"), "verdict": verdict, "labels": ",".join(labels[:4])})
rows.sort(key=lambda x: (x["verdict"] != "OFFLINE", x["name"]))
print(f"{'runner':<28} {'verdict':<8} labels")
for x in rows:
    print(f"{x['name'][:28]:<28} {x['verdict']:<8} {x['labels']}")
counts = {}
for x in rows:
    counts[x["verdict"]] = counts.get(x["verdict"], 0) + 1
print()
print("counts:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
receipt = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
print("FLEET_RECEIPT", receipt)
# The verdict that matters: any OFFLINE seat means a job assigned there dies as "canceled".
print("RESULT:", "POOL-DEGRADED — an offline runner will cancel jobs" if counts.get("OFFLINE")
      else "POOL-HEALTHY")
PY
