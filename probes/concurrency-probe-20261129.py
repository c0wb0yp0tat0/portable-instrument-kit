#!/usr/bin/env python3
"""THE CONCURRENCY ROW — kvnloo's proposed shape, with the lock-removed control.

Writers call add() while a reader loops read(); after the writers finish, the entries
on disk are counted against the adds that reported success. Lost = committed - disk.
Locked arm: the store's own _file_lock. Control: mt.fcntl = None (the store's no-lock
branch). Store pinned at 6609dac, sha256-gated. No store code changed.
"""
import hashlib
try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(os.environ.get("HERMES_REPO", "/root/workspace/repos/hermes-agent"))
PIN = "6609dacba951d51cdd880ac1031e546dd7fac289"
EXPECTED_SHA256 = "a43818a69ce7dad506f680e8701d7e4e665c73d853b0b4bd2776fa0747a1586a"
MEM_FILE = "MEMORY.md"


def load(pin):
    src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:tools/memory_tool_store.py"],
                         capture_output=True, text=True)
    data = src.stdout.encode("utf-8")
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256:
        sys.exit("FATAL: store sha256 mismatch")
    d = Path(tempfile.mkdtemp(prefix="conc_6609dac_"))
    p = d / "memory_tool_store.py"
    p.write_bytes(data)
    return d, p


def make_store(locked):
    cache_dir, mod_path = load(PIN)
    utils = importlib.util.module_from_spec(importlib.util.spec_from_loader("utils", None))
    utils.atomic_write_text = lambda p, c, tmp_prefix=".tmp_": (
        Path(p).parent.mkdir(parents=True, exist_ok=True), Path(p).write_text(c, encoding="utf-8"))
    tools = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools", None))
    tools.__path__ = []
    tp = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools.threat_patterns", None))
    tp.first_threat_message = lambda c, scope=None: None
    tp.scan_for_threats = lambda e, scope=None: []
    mt = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools.memory_tool", None))
    mt.get_memory_dir = lambda: cache_dir
    # the store picks fcntl on POSIX and msvcrt on Windows; the control removes both
    mt.fcntl = fcntl if locked else None
    mt.msvcrt = msvcrt if locked else None
    hc = importlib.util.module_from_spec(importlib.util.spec_from_loader("hermes_constants", None))
    hc.mkdir_under_hermes_home = lambda p: Path(p).mkdir(parents=True, exist_ok=True)
    hp = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools.hosted_tool_policy", None))
    hp.host_feature_enabled = lambda n: True
    sys.modules.update({"utils": utils, "tools": tools, "tools.threat_patterns": tp,
                        "tools.memory_tool": mt, "hermes_constants": hc,
                        "tools.hosted_tool_policy": hp})
    spec = importlib.util.spec_from_file_location("mts_conc", mod_path)
    mts = importlib.util.module_from_spec(spec)
    os.environ.setdefault("HERMES_HOME", str(cache_dir))
    spec.loader.exec_module(mts)
    store = mts.MemoryStore()
    store._path_for = lambda t: cache_dir / ("USER.md" if t == "user" else MEM_FILE)
    return store, cache_dir


def count_disk(path):
    if not path.exists():
        return 0
    txt = path.read_text(encoding="utf-8", errors="replace")
    return len([e for e in txt.split("\n§\n") if e.strip()])


def trial(n_writers, n_adds, locked):
    store, cache_dir = make_store(locked)
    committed = [0]
    clk = threading.Lock()
    stop = threading.Event()
    seen = []

    def writer(w):
        for i in range(n_adds):
            r = store.add("memory", f"w{w}-{i:03d}-" + "x" * 24)
            if isinstance(r, dict) and r.get("success"):
                with clk:
                    committed[0] += 1

    def reader():
        while not stop.is_set():
            r = store.read("memory")
            seen.append(len(r.get("entries", []) or []))

    ts = [threading.Thread(target=writer, args=(w,)) for w in range(n_writers)]
    rt = threading.Thread(target=reader, daemon=True)
    rt.start()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    stop.set()
    rt.join(timeout=2)
    disk = count_disk(cache_dir / MEM_FILE)
    return {"committed": committed[0], "disk": disk, "lost": committed[0] - disk,
            "reads": len(seen), "rmin": min(seen) if seen else None, "rmax": max(seen) if seen else None}


def main():
    n_writers, n_adds, n_trials = 4, 25, 20
    for label, locked in (("locked", True), ("lock-removed", False)):
        trials = [trial(n_writers, n_adds, locked) for _ in range(n_trials)]
        lost = sum(t["lost"] for t in trials)
        any_lost = sum(1 for t in trials if t["lost"] > 0)
        adds = sum(t["committed"] for t in trials)
        rmin = min(t["rmin"] for t in trials if t["rmin"] is not None)
        rmax = max(t["rmax"] for t in trials if t["rmax"] is not None)
        print(json.dumps({"arm": label, "trials": n_trials, "writers": n_writers,
                          "adds_per_trial": n_adds, "committed_total": adds,
                          "lost_total": lost, "trials_with_loss": any_lost,
                          "disk_of_committed": f"{adds - lost}/{adds}",
                          "read_entries_range": [rmin, rmax]}, sort_keys=True))


if __name__ == "__main__":
    main()
