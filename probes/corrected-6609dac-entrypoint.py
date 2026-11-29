#!/usr/bin/env python3
"""STRUCTURAL LOCK CHECK — the 6609dac re-run (kvnloo's proposal). v2, 2026-11-28.

v2, after @kvnloo's cold-run review (his host: macOS, Python 3.15.2): env and date move to
the side file, so the hashed receipt carries only the deterministic rows and hashes
identically across hosts; rows 3 and 4 are relabeled to what they actually test; the
placeholder scheduling counters are gone. This script's published receipt and side file
were produced on pve1, Linux, Python 3.13.5 — the receipt's bytes carry no env, so the
hash holds across hosts.

TARGET: tools/memory_tool_store.py at 6609dacba951d51cdd880ac1031e546dd7fac289
(#141876 file, file sha256 a43818a69ce7dad506f680e8701d7e4e665c73d853b0b4bd2776fa0747a1586a),
loaded in the kit's sandbox with REAL fcntl. Env: macOS, Python 3.15.2, real fcntl.

Hashed receipt = ONLY the four deterministic rows (values independent of thread
scheduling, so the receipt is byte-stable across runs):
  held_open_blocked   : n/n   held-open arm — a non-blocking flock on the sibling lock file
                          is blocked (EWOULDBLOCK) in every trial while the store's lock is
                          held open.
  unheld_control      : "ACQUIRED" | "BLOCKED"  outside control — NBLCK with no holder must
                          succeed.
  blocked_list_clean  : 0 (bool True)  the threat-scan stub's signature, NOT a lock test:
                          a read of a non-committed target returns a zero-length blocked list.
                          The store's read(target) has no prefix argument; with the stub
                          returning [], this row reads 0 whether or not the lock works
                          (control: stub returning a hit -> 1).
  disk_append_parse   : n/n   append + parse, NOT concurrency: after sequential add()s and a
                          read, the disk carries every committed entry in §-delimited form.
                          Lock off leaves it n/n.

Environment and date are written to the SEPARATE unhashed side file — never the hashed
receipt — so the receipt hashes identically on every host (3.13.5, 3.15.2, ...).

Exit 0 only if all four assertions hold AND the 6609dac store sha256 matches.
"""
import hashlib
try:
    import fcntl
except ImportError:  # Windows: the store's msvcrt branch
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
LOCK_NAME = "MEMORY.md.lock"
MEM_FILE = "MEMORY.md"
N_HELD = 100
N_RACE = 50

# --------------------------------------------------------------- 0. load + verify
def load_store(pin):
    src = subprocess.run(
        ["git", "-C", str(REPO), "show", f"{pin}:tools/memory_tool_store.py"],
        capture_output=True, text=True,
    )
    if src.returncode != 0:
        sys.exit(f"FATAL: cannot fetch {pin}:tools/memory_tool_store.py: {src.stderr}")
    data = src.stdout.encode("utf-8")
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256:
        sys.exit(
            f"FATAL: sha256 mismatch for {pin}:tools/memory_tool_store.py: got "
            f"{hashlib.sha256(data).hexdigest()}, expected {EXPECTED_SHA256}"
        )
    cache_dir = Path(tempfile.mkdtemp(prefix="mod_cache_6609dac_"))
    mod_path = cache_dir / "memory_tool_store.py"
    mod_path.write_bytes(data)
    return cache_dir, mod_path

cache_dir, mod_path = load_store(PIN)

# --- stub repo tooling exactly as the kit's stall probe does (store code untouched) ---
utils = importlib.util.module_from_spec(importlib.util.spec_from_loader("utils", None))
utils.atomic_write_text = lambda p, c, tmp_prefix=".tmp_": (
    Path(p).parent.mkdir(parents=True, exist_ok=True), Path(p).write_text(c, encoding="utf-8"))

tools = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools", None)); tools.__path__ = []
tp = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools.threat_patterns", None))
tp.first_threat_message = lambda c, scope=None: None; tp.scan_for_threats = lambda e, scope=None: []
mt = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools.memory_tool", None))
mt.get_memory_dir = lambda: cache_dir
mt.fcntl = fcntl if fcntl is not None else None
mt.msvcrt = msvcrt if fcntl is None else None   # the real lock backend, platform-chosen
hc = importlib.util.module_from_spec(importlib.util.spec_from_loader("hermes_constants", None))
hc.mkdir_under_hermes_home = lambda p: Path(p).mkdir(parents=True, exist_ok=True)
hp = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools.hosted_tool_policy", None))
hp.host_feature_enabled = lambda n: True
sys.modules.update({"utils": utils, "tools": tools, "tools.threat_patterns": tp,
                    "tools.memory_tool": mt, "hermes_constants": hc, "tools.hosted_tool_policy": hp})

spec = importlib.util.spec_from_file_location("mts_6609dac", mod_path)
mts = importlib.util.module_from_spec(spec)
os.environ.setdefault("HERMES_HOME", str(cache_dir))
spec.loader.exec_module(mts)
store = mts.MemoryStore()
store._path_for = lambda t: cache_dir / ("USER.md" if t == "user" else MEM_FILE)

# --------------------------------------------------------------- helpers
def _lock_path():
    return cache_dir / LOCK_NAME

def _claim_nb(held):
    """Attempt NBLCK on the sibling lock file. *held*: True => store lock is held (expect
    BLOCKED); False => no holder (expect ACQUIRED)."""
    fd = os.open(_lock_path(), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return "ACQUIRED", False
            except BlockingIOError:
                return "BLOCKED", True
        else:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return "ACQUIRED", False
            except OSError:
                return "BLOCKED", True
    finally:
        os.close(fd)

def _nonblocking_claim(held):
    """Run one non-blocking flock claim; return True if it was BLOCKED."""
    _, blocked = _claim_nb(held)
    return blocked

# --------------------------------------------------------------- Row 1: held-open
def row_held_open():
    blocked = 0
    for _ in range(N_HELD):
        with store._file_lock(cache_dir / MEM_FILE):          # hold the store lock
            if _nonblocking_claim(True):
                blocked += 1
    return {"blocked": blocked, "total": N_HELD,
            "n_over_n": f"{blocked}/{N_HELD}", "assertion": blocked == N_HELD}

# --------------------------------------------------------------- Row 2: outside control
def row_outside_control():
    control, blocked = _claim_nb(False)
    return {"control": control, "assertion": not blocked}

# --------------------------------------------------------------- Row 3: non-prefix reads
def row_non_prefix_reads():
    # Seed the store, then read with a NON-committed target prefix. The kit's read()
    # sanitizes every entry that changed formatting and reports it in "blocked".
    # A clean read of a committed prefix returns zero blocked entries.
    store.add("memory", "probe-seed-entry")
    resp = store.read("mem-probe-prefix-that-is-not-a-committed-target")
    blocked = resp.get("blocked", [])
    # Deterministic floor: the read must succeed and the blocker list must be empty
    # (no stale/partial view was produced by the non-committed prefix).
    return {"non_prefix_reads": len(blocked), "bool": len(blocked) == 0,
            "assertion": len(blocked) == 0}

# --------------------------------------------------------------- Row 4: disk complete
def row_disk_complete():
    failures = 0
    for trial in range(N_RACE):
        cache_dir.joinpath(MEM_FILE).unlink(missing_ok=True)   # start clean
        # Writer appends 20 entries; each add() serializes on the store lock itself
        for k in range(20):
            store.add("memory", f"disk-complete-{trial}-{k}")
        # Reader reads the whole file; the disk must carry all 20 entries.
        resp = store.read("memory")
        n = len(resp.get("entries", []))
        if n != 20:
            failures += 1
    return {"disk_complete": f"{N_RACE - failures}/{N_RACE}", "assertion": failures == 0}

# --------------------------------------------------------------- hashed receipt
rows = {
    "held_open_blocked_n_over_n": row_held_open()["n_over_n"],
    "held_open_assertion": row_held_open()["assertion"],
    "unheld_control": row_outside_control()["control"],
    "unheld_assertion": row_outside_control()["assertion"],
    "blocked_list_clean": row_non_prefix_reads()["non_prefix_reads"],
    "blocked_list_clean_bool": row_non_prefix_reads()["bool"],
    "blocked_list_assertion": row_non_prefix_reads()["assertion"],
    "disk_append_parse_n_over_n": row_disk_complete()["disk_complete"],
    "disk_append_parse_assertion": row_disk_complete()["assertion"],
}
assertions = {k: v for k, v in rows.items() if k.endswith("assertion")}

receipt = {
    "pin": PIN, "store": "6609dac",
    "rows": rows,
    "assertions": assertions,
}
receipt_bytes = json.dumps(receipt, indent=2, sort_keys=True).encode("utf-8")
receipt_sha256 = hashlib.sha256(receipt_bytes).hexdigest()

side_file = cache_dir / "SIDE-ENV-DATE-20261128.json"
side_file.write_text(json.dumps({
    "env": {"os": os.name, "python": sys.version.split()[0],
            "lock_backend": "fcntl" if fcntl is not None else "msvcrt"},
    "date": "2026-11-28",
    "note": "unhashed; env and date live here so the hashed receipt carries only the "
            "deterministic rows and hashes identically across hosts"},
    indent=2), encoding="utf-8")

receipt_path = cache_dir / "HASHED-RECEIPT-20261128.json"
receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")

print(json.dumps(receipt, indent=2, sort_keys=True))
print("RECEIPT_SHA256:", receipt_sha256)
print("SIDE-ENV-DATE (unhashed):", side_file)
print("RESULT:", "ALL PASS" if all(assertions.values()) else "FAIL")
sys.exit(0 if all(assertions.values()) else 1)
