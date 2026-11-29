"""Read-restore cycle probe — the Phase-1 instrument.

Measures the store's READ path over N write→read cycles:
  - misses: a fresh process reading from disk does not see the latest committed value
  - the miss-rate trend across buckets (the discriminator in 021)
  - cold-detail resolution: after a fresh restart, what fraction of distinct details survive

Deterministic rows only; env/date go in an unhashed side file (the v2 discipline).
Store pinned at 6609dac; sha256-gated. No store code changed.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# default to THIS file's repo, never a host-specific path: the instrument must run on any seat
REPO = Path(os.environ.get("HERMES_REPO", str(Path(__file__).resolve().parents[1])))
PIN = os.environ.get("PIN_OVERRIDE", "6609dacba951d51cdd880ac1031e546dd7fac289")
EXPECTED_SHA256 = "a43818a69ce7dad506f680e8701d7e4e665c73d853b0b4bd2776fa0747a1586a"
N = int(os.environ.get("CYCLES", "300"))
BUCKET = int(os.environ.get("BUCKET", "50"))
WRITER_PATCHES = int(os.environ.get("WRITER_PATCHES", "200"))
CONTROL_RUN = os.environ.get("CONTROL_RUN") == "1"
PRESSURE_ENTRIES = int(os.environ.get("PRESSURE_ENTRIES", "80"))


def load_store(pin):
    store_file = os.environ.get("STORE_FILE")
    if store_file:
        data = Path(store_file).read_bytes()
    else:
        src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:tools/memory_tool_store.py"],
                             capture_output=True, text=True)
        if src.returncode != 0:
            # the kit carries the pinned artifact so a seat needs no git history;
            # the sha check below still decides whether it is the right bytes
            fixture = REPO / "kit" / "fixtures" / f"store-{pin[:7]}.py"
            if not fixture.exists():
                sys.exit(f"FATAL: cannot fetch {pin}:tools/memory_tool_store.py ({src.stderr.strip()}) "
                         f"and no fixture at {fixture}")
            data = fixture.read_bytes()
        else:
            data = src.stdout.encode("utf-8")
    got = hashlib.sha256(data).hexdigest()
    allow_unverified = os.environ.get("ALLOW_UNVERIFIED_STORE") == "1"
    if got != EXPECTED_SHA256 and not allow_unverified:
        sys.exit(f"FATAL: sha256 mismatch for {pin}:tools/memory_tool_store.py: got {got}, expected {EXPECTED_SHA256}"
                 " (set ALLOW_UNVERIFIED_STORE=1 only for a deliberate mutant)")
    print(f"STORE_SHA256: {got}")
    print(f"STORE_BINDING: {'pinned' if got == EXPECTED_SHA256 else 'unverified (ALLOW_UNVERIFIED_STORE=1)'}")
    d = Path(tempfile.mkdtemp(prefix="rr_cache_6609dac_"))
    (d / "memory_tool_store.py").write_bytes(data)
    (d / "tools").mkdir(exist_ok=True)
    (d / "tools" / "__init__.py").write_text("", encoding="utf-8")
    (d / "tools" / "memory_tool_store.py").write_bytes(data)
    (d / "tools" / "memory_tool.py").write_text(
        "from pathlib import Path\n"
        "try:\n    import fcntl\nexcept ImportError:\n    fcntl = None\n"
        "try:\n    import msvcrt\nexcept ImportError:\n    msvcrt = None\n"
        "_BASE = None\n"
        "def set_base(p):\n    global _BASE\n    _BASE = Path(p)\n"
        "def get_memory_dir():\n    return _BASE\n", encoding="utf-8")
    # Use the PIN's real utils.py, not a stub: the store calls atomic_replace(), which has
    # Windows contention handling (winerror 5/32/33 -> bounded retry -> in-place rewrite).
    # A hand-written os.replace stub is not the store's write path and must never be measured as if it were.
    utils_src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:utils.py"], capture_output=True)
    if utils_src.returncode == 0 and utils_src.stdout:
        (d / "utils.py").write_bytes(utils_src.stdout)
    elif (REPO / "kit" / "fixtures" / f"utils-{pin[:7]}.py").exists():
        (d / "utils.py").write_bytes((REPO / "kit" / "fixtures" / f"utils-{pin[:7]}.py").read_bytes())
    else:
        (d / "utils.py").write_text(
            "import os, tempfile\nfrom pathlib import Path\ndef atomic_replace(tmp, target):\n"
            "    os.replace(tmp, target); return str(target)\n", encoding="utf-8")
    (d / "agent").mkdir(exist_ok=True)
    (d / "agent" / "__init__.py").write_text("", encoding="utf-8")
    (d / "agent" / "retry_utils.py").write_text(
        "import random, time\ndef jittered_backoff(attempt, base_delay=0.01, max_delay=0.2):\n"
        "    return min(max_delay, base_delay * (2 ** (attempt - 1))) * (0.5 + random.random() / 2)\n",
        encoding="utf-8")
    (d / "hermes_yaml.py").write_text(
        "# import-compatible shim: the store's write path never touches YAML\n"
        "import json\ndef safe_dump(data, stream=None, **kw):\n"
        "    s = json.dumps(data, indent=2)\n"
        "    if stream is not None:\n        stream.write(s); return None\n    return s\n"
        "def safe_load(s, *a, **k):\n    return json.loads(s)\n"
        "def roundtrip_yaml(*a, **k):\n    raise RuntimeError('hermes_yaml shim: roundtrip unavailable')\n",
        encoding="utf-8")
    (d / "hermes_constants.py").write_text(
        "from pathlib import Path\n"
        "def mkdir_under_hermes_home(p):\n"
        "    p = Path(p); p.mkdir(parents=True, exist_ok=True); return p\n", encoding="utf-8")
    for helper in ("threat_patterns.py",):
        pin_src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:tools/{helper}"],
                                 capture_output=True)
        if pin_src.returncode == 0 and pin_src.stdout:
            (d / "tools" / helper).write_bytes(pin_src.stdout)
        elif (REPO / "kit" / "fixtures" / f"{helper[:-3]}-{pin[:7]}.py").exists():
            (d / "tools" / helper).write_bytes(
                (REPO / "kit" / "fixtures" / f"{helper[:-3]}-{pin[:7]}.py").read_bytes())
        else:
            local = REPO / "tools" / helper
            if local.exists():
                (d / "tools" / helper).write_bytes(local.read_bytes())
    return d


def _writer_child(cache, fixture, patches):
    if os.environ.get("WRITER_CHILD_BREAK") == "1":
        # TEST HOOK: a deliberately dead child, to prove HARNESS-FAULT fires.
        return subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(1)"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(cache)!r})\n"
        "from tools import memory_tool\n"
        "from tools.memory_tool_store import MemoryStore\n"
        f"memory_tool.set_base({str(fixture)!r})\n"
        f"for i in range(1, {patches} + 1):\n"
        "    st = MemoryStore(); st.load_from_disk()\n"
        "    st.replace('memory', f'W: {i-1}', f'W: {i}')\n"
        f"print('WROTE', {patches})\n"
    )
    return subprocess.Popen([sys.executable, "-c", code],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def main():
    t_start = time.time()
    cache = load_store(PIN)
    sys.path.insert(0, str(REPO))
    sys.path.insert(0, str(cache))
    from tools import memory_tool
    from tools.memory_tool_store import MemoryStore

    fixture = Path(tempfile.mkdtemp(prefix="rr_fixture_"))
    memory_tool.set_base(fixture)

    def fresh():
        s = MemoryStore()
        s.load_from_disk()
        return s

    (fixture / "MEMORY.md").write_text("K: 0", encoding="utf-8")

    misses = []
    stale_reads = 0
    phantom_reads = 0
    bits_rewritten = 0
    t0 = time.time()
    for i in range(1, N + 1):
        bits_rewritten += (fixture / "MEMORY.md").stat().st_size * 8
        st = fresh()
        r = st.replace("memory", f"K: {i-1}", f"K: {i}")
        if not r.get("success"):
            sys.exit(f"FATAL: replace failed at cycle {i}: {r}")
        read = fresh()
        got = read.format_for_system_prompt("memory") or ""
        raw = (fixture / "MEMORY.md").read_text(encoding="utf-8")
        indep = "\n".join(e for e in raw.split("\n\u00a7\n") if e.strip())
        byte_has = f"K: {i}" in indep
        store_has = f"K: {i}" in got
        if byte_has and not store_has:
            stale_reads += 1
        if store_has and not byte_has:
            phantom_reads += 1
        if f"K: {i}" not in got:
            misses.append(i)

    elapsed = round(time.time() - t0, 3)

    # cold-detail resolution: distinct details in a bounded file, fresh restart
    (fixture / "MEMORY.md").write_text("\n§\n".join(f"D{n:03d}: detail-{n}" for n in range(20)), encoding="utf-8")
    cold = fresh()
    block = cold.format_for_system_prompt("memory") or ""
    survived = sum(1 for n in range(20) if f"detail-{n}" in block)
    cold_detail = round(survived / 20, 4)

    # ---------------- Arm B: concurrent writer ----------------
    (fixture / "MEMORY.md").write_text("W: 0", encoding="utf-8")
    proc = _writer_child(cache, fixture, WRITER_PATCHES)
    rollbacks, reads, last_gen = 0, 0, 0
    while proc.poll() is None:
        blk = fresh().format_for_system_prompt("memory") or ""
        reads += 1
        gen = 0
        for tok in blk.replace("\n", " ").split():
            if tok.startswith("W:"):
                try:
                    gen = int(tok[2:].strip(":,;"))
                except ValueError:
                    pass
        if gen and gen < last_gen:
            rollbacks += 1
        last_gen = max(last_gen, gen)
    out, err = proc.communicate()
    harness_fault = False
    # console-only diagnostics: the child's own health, never part of the hashed rows
    print(f"WRITER_CHILD: rc={proc.returncode} stdout={out.strip()[:120]!r} stderr={err.strip()[:2000]!r}")
    if proc.returncode != 0:
        low = err.lower()
        if "winerror 5" in low or "failed to write" in low or "permissionerror" in low:
            print("WRITER_CHILD_FAILED: STORE-WRITE-FAILED — the store's own write path raised")
            print("  class: atomic replace refused while a reader held the file (Windows: WinError 5)")
            print("  meaning: concurrent read+write is BROKEN on this platform, and it fails loudly")
        else:
            print("WRITER_CHILD_FAILED: the concurrent arm measured a dead writer, not a store")
        # SIGNAL 2: the same harness, run against the known-good pinned store.
        # If it fails too, the fault is the harness, not the store — never a FINDING.
        if not CONTROL_RUN:
            cenv = dict(os.environ, CONTROL_RUN="1", CYCLES="60")
            cenv.pop("STORE_FILE", None)
            cenv.pop("ALLOW_UNVERIFIED_STORE", None)
            ctrl = subprocess.run([sys.executable, __file__], capture_output=True, text=True, env=cenv)
            if "WRITER_CHILD: rc=0" not in ctrl.stdout:
                harness_fault = True
                print("CONTROL: the same harness failed against the pinned store too")
                print("VERDICT: HARNESS-FAULT — the candidate never produced a valid measurement")
    final_ok = f"W: {WRITER_PATCHES}" in (fresh().format_for_system_prompt("memory") or "")

    # ---------------- Arm C: pressure ----------------
    entries = [f"P{n:03d}: " + ("x" * 30) for n in range(PRESSURE_ENTRIES)]
    (fixture / "MEMORY.md").write_text("\n§\n".join(entries), encoding="utf-8")
    over = fresh()
    add_res = over.add("memory", "OVERFLOW: should be refused")
    refused = not add_res.get("success")
    blk = fresh().format_for_system_prompt("memory") or ""
    survivors = sum(1 for n in range(PRESSURE_ENTRIES) if f"P{n:03d}:" in blk)

    # ---------------- Arm D: null (the stopping clock) ----------------
    (fixture / "MEMORY.md").write_text("N: 0", encoding="utf-8")
    null_reads = 20
    file_hashes, block_hashes = set(), set()
    for _ in range(null_reads):
        got = fresh().format_for_system_prompt("memory") or ""
        file_hashes.add(hashlib.sha256((fixture / "MEMORY.md").read_bytes()).hexdigest())
        block_hashes.add(hashlib.sha256(got.encode()).hexdigest())
    null_stable = len(file_hashes) == 1 and len(block_hashes) == 1

    buckets = []
    for start in range(1, N + 1, BUCKET):
        end = min(start + BUCKET - 1, N)
        m = sum(1 for i in misses if start <= i <= end)
        buckets.append({"from": start, "to": end, "misses": m})

    rows = {
        "cycles": N,
        "bucket": BUCKET,
        "buckets": buckets,
        "miss_total": len(misses),
        "miss_rate": round(len(misses) / N, 6),
        "cold_detail_resolution": cold_detail,
        "cold_details_survived": survived,
        "cold_details_total": 20,
        "oracle": {"stale_reads": stale_reads, "phantom_reads": phantom_reads},
        "proper_time": {"cycles": N, "bits_rewritten": bits_rewritten},
        "null_arm": {"reads": null_reads, "stable": null_stable},
        "concurrent": {"writer_patches": WRITER_PATCHES, "rollbacks": rollbacks,
                       "final_converged": final_ok},
        "pressure": {"entries": PRESSURE_ENTRIES, "add_refused": refused,
                     "survivors": survivors},
        "store": "6609dac",
    }
    # hash only deterministic rows; wall-clock lives beside env in the side file
    hashed = {k: v for k, v in rows.items() if k != "elapsed_s"}
    receipt = hashlib.sha256(json.dumps(hashed, sort_keys=True).encode()).hexdigest()
    print(json.dumps(rows, indent=2, sort_keys=True))
    print(f"RECEIPT_SHA256: {receipt}")

    t_end = time.time()
    duration = round(t_end - t_start, 6)
    side = {
        "clock": {
            "external": {"start_epoch": round(t_start, 6), "end_epoch": round(t_end, 6),
                         "duration_s": duration},
            "internal": {"bits_rewritten": bits_rewritten,
                         "bits_per_second": round(bits_rewritten / duration, 3) if duration else None},
            "note": "hybrid clock: external timestamps + internal proper time (bits); unhashed by design",
        },
        "env": {"os": os.name, "python": ".".join(map(str, sys.version_info[:3])),
                "lock_backend": "msvcrt" if os.name == "nt" else "fcntl"},
        "volatile": {"reads_during_write": reads},
        "date": time.strftime("%Y-%m-%d"),
        "note": "unhashed; env, date and volatile counters live here so the hashed receipt carries only deterministic rows",
    }
    sp = fixture / "SIDE-ENV-DATE.json"
    sp.write_text(json.dumps(side, indent=2), encoding="utf-8")
    print(f"SIDE-ENV-DATE (unhashed): {sp}")
    print(f"CLOCK external_s={duration} bits_rewritten={bits_rewritten} bits_per_s={side['clock']['internal']['bits_per_second']}")
    # WEIGH: name the rows a verdict stands on. Console-only (never hashed), so the anchor cannot move.
    load_bearing = []
    if misses: load_bearing.append(f"miss_total={len(misses)}")
    if cold_detail < 0.9: load_bearing.append(f"cold_detail_resolution={cold_detail}")
    if rollbacks: load_bearing.append(f"rollbacks={rollbacks}")
    if not final_ok: load_bearing.append("final_converged=false")
    if not refused: load_bearing.append("pressure_add_refused=false")
    if survivors != PRESSURE_ENTRIES: load_bearing.append(f"survivors={survivors}/{PRESSURE_ENTRIES}")
    if stale_reads: load_bearing.append(f"stale_reads={stale_reads}")
    if phantom_reads: load_bearing.append(f"phantom_reads={phantom_reads}")
    if not null_stable: load_bearing.append("null_arm_stable=false")
    print("FINDING_ROWS:", ", ".join(load_bearing) if load_bearing else "none")
    ok = (not misses and cold_detail >= 0.9 and rollbacks == 0 and final_ok
          and refused and survivors == PRESSURE_ENTRIES
          and stale_reads == 0 and phantom_reads == 0 and null_stable)
    if harness_fault:
        print("RESULT: HARNESS-FAULT")
        return 3
    print("RESULT:", "ALL PASS" if ok else "FINDING")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
