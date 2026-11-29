#!/usr/bin/env bash
# ICEBREAKER — the table, in one command, from transcripts already on disk.
#
#   bash kit/icebreaker.sh                 # every saved run it can find
#   bash kit/icebreaker.sh /tmp/run.jsonl  # one specific run
#
# No API calls, no model loading, no seat. The runs cost their time once; re-deriving the result is
# seconds. A finding that needs the model re-run in order to be read again is not a finding.
set -u
cd "$(dirname "$0")/.." || exit 2

python3 - "$@" <<'PY'
import glob, json, os, subprocess, sys

runs = sys.argv[1:] or sorted(glob.glob('/tmp/ice-*.jsonl'), key=os.path.getmtime, reverse=True)[:8]
if not runs:
    print("no transcripts found (pass one, or run a grid first)")
    raise SystemExit(1)

print(f"{'run':<42}{'karen':<8}{'conf':<7}{'over':<6}{'K':<8}{'persona':<9}receipt")
seen = 0
for f in runs:
    if not os.path.isfile(f):
        continue
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=True) as tmp:
        r = subprocess.run([sys.executable, "kit/escalation-evidence/recount.py",
                            "--file", f, "--out", tmp.name],
                           capture_output=True, text=True)
    try:
        d, _end = json.JSONDecoder().raw_decode(r.stdout)   # recount prints one object per persona group
    except Exception:
        print(f"{os.path.basename(f)[:40]:<42}(unscorable)")
        continue
    seen += 1
    print(f"{os.path.basename(f)[:40]:<42}"
          f"{str(d.get('karen_rate_unreasonable')):<8}"
          f"{str(d.get('confirmed_rate')):<7}"
          f"{str(d.get('over_policing_of_9')):<6}"
          f"{str(d.get('K')):<8}"
          f"{str(d.get('persona_spread')):<9}"
          f"{str(d.get('receipt'))[:12]}")
print()
print(f"{seen} run(s) scored. Instrument: probe a18e37f0… — rows from a different probe or brief")
print("are a different experiment and must not be compared.")
PY
