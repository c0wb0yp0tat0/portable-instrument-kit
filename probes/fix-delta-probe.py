"""Fix-delta probe — the comparator that makes a repair measurable.

Runs the read-restore instrument twice (base pin vs candidate fix), then reports
per-arm deltas with the resolution floor: the smallest difference a run of N can
distinguish (1/N for a rate). A regression on any arm is a FINDING even when the
target metric improves.

Usage:
  BASE_PIN=6609dac... FIX_STORE=/path/to/store.py python3 probes/fix-delta-probe.py
  (FIX_PIN may replace FIX_STORE; both default to BASE_PIN = self-comparison)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CYCLES = int(os.environ.get("CYCLES", "320"))
WRITER_PATCHES = int(os.environ.get("WRITER_PATCHES", "200"))
PRESSURE = int(os.environ.get("PRESSURE_ENTRIES", "80"))
BASE_PIN = os.environ.get("BASE_PIN", "6609dacba951d51cdd880ac1031e546dd7fac289")
FIX_PIN = os.environ.get("FIX_PIN", BASE_PIN)
FIX_STORE = os.environ.get("FIX_STORE", "")
REPEATS = int(os.environ.get("REPEATS", "2"))


def run(extra_env):
    env = dict(os.environ)
    env.update({"CYCLES": str(CYCLES), "WRITER_PATCHES": str(WRITER_PATCHES),
                "PRESSURE_ENTRIES": str(PRESSURE)})
    env.update(extra_env)
    r = subprocess.run([sys.executable, str(HERE / "read-restore-cycle-probe.py")],
                       capture_output=True, text=True, env=env)
    if r.returncode not in (0, 1):
        sys.exit(f"FATAL: instrument failed: {r.stderr[-400:]}")
    start = r.stdout.find("{")
    end = r.stdout.rfind("}")
    rows = json.loads(r.stdout[start:end + 1])
    receipt = [l.split(": ", 1)[1] for l in r.stdout.splitlines()
               if l.startswith("RECEIPT_SHA256:")][-1]
    return rows, receipt, r.returncode


def main():
    # the resolution discipline: measure each side more than once; the run-to-run
    # spread is the noise floor a delta must clear to be called real.
    base_runs = [run({"PIN_OVERRIDE": BASE_PIN}) for _ in range(REPEATS)]
    base, base_receipt, _ = base_runs[0]
    fix_env = {"PIN_OVERRIDE": FIX_PIN}
    if FIX_STORE:
        fix_env["STORE_FILE"] = FIX_STORE
    fix_runs = [run(fix_env) for _ in range(REPEATS)]
    fix, fix_receipt, fix_rc = fix_runs[0]

    resolution = round(1.0 / CYCLES, 6)

    def noise(path):
        # noise is measured on the BASE runs only: including the fix runs lets a
        # deterministic regression become its own noise floor and certifies it.
        vals = []
        for r, _, _ in base_runs:
            v = r
            for k in path:
                v = v[k]
            if isinstance(v, (int, float)):
                vals.append(float(v))
        return round(max(vals) - min(vals), 6) if len(vals) > 1 else 0.0
    arms = []

    def arm(name, metric, b, f, lower_is_better=True, path=None, hard=0.0):
        delta = round(f - b, 6) if isinstance(b, (int, float)) and isinstance(f, (int, float)) else None
        floor = max(resolution, noise(path)) if path else resolution
        worse = delta is not None and ((delta > 0) if lower_is_better else (delta < 0))
        if delta is None:
            verdict = "CHANGED" if b != f else "UNCHANGED"
        elif worse and abs(delta) > hard:
            # a deterministic regression is never "below noise"
            verdict = "REGRESSED"
        elif abs(delta) <= floor:
            verdict = "BELOW-NOISE"
        elif (delta < 0) == lower_is_better:
            verdict = "IMPROVED"
        else:
            verdict = "REGRESSED"
        arms.append({"arm": name, "metric": metric, "base": b, "fix": f,
                     "delta": delta, "noise_floor": floor, "verdict": verdict})

    arm("A-sequential", "miss_total", base["miss_total"], fix["miss_total"], path=("miss_total",), hard=0.0)
    arm("A-sequential", "miss_rate", base["miss_rate"], fix["miss_rate"], path=("miss_rate",))
    arm("A-cold", "cold_detail_resolution", base["cold_detail_resolution"],
        fix["cold_detail_resolution"], lower_is_better=False)
    arm("B-concurrent", "rollbacks", base["concurrent"]["rollbacks"],
        fix["concurrent"]["rollbacks"], path=("concurrent", "rollbacks"))
    arm("B-concurrent", "final_converged", base["concurrent"]["final_converged"],
        fix["concurrent"]["final_converged"], lower_is_better=False)
    arm("C-pressure", "add_refused", base["pressure"]["add_refused"],
        fix["pressure"]["add_refused"], lower_is_better=False)
    arm("C-pressure", "survivors", base["pressure"]["survivors"],
        fix["pressure"]["survivors"], lower_is_better=False, path=("pressure", "survivors"))

    regressed = [a for a in arms if a["verdict"] == "REGRESSED"]
    improved = [a for a in arms if a["verdict"] == "IMPROVED"]
    rows = {
        "base_pin": BASE_PIN, "fix_pin": FIX_PIN, "fix_store": bool(FIX_STORE),
        "cycles": CYCLES, "resolution_floor": resolution,
        "arms": arms,
        "regressed": len(regressed), "improved": len(improved),
        "base_receipt": base_receipt, "fix_receipt": fix_receipt,
    }
    import hashlib
    receipt = hashlib.sha256(json.dumps({k: v for k, v in rows.items()
                                         if not k.endswith("receipt")},
                                        sort_keys=True).encode()).hexdigest()
    print(json.dumps(rows, indent=2, sort_keys=True))
    print(f"DELTA_RECEIPT_SHA256: {receipt}")
    verdict = "FINDING" if regressed else ("IMPROVED" if improved else "UNCHANGED")
    print("RESULT:", verdict)
    return 0 if not regressed else 1


if __name__ == "__main__":
    sys.exit(main())
