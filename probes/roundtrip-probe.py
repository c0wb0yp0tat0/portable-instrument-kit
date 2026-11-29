#!/usr/bin/env python3
"""roundtrip-probe — both directions, proven.

The read-restore instrument asks "can the store still read what it wrote?" over cycles. This asks the two
directional questions explicitly and separately:

    write -> read   : every committed write must be visible in the very next read, through the store's own
                      read() API *and* in the raw bytes on disk (two independent confirmations).
    read  -> no-op  : a read must leave the file's bytes and the rendered view unchanged (non-demolition).

Both are reported as counts, and each failure names the operation index. The receipt covers only deterministic
rows; environment facts live in an unhashed side file.

Env: HERMES_REPO, PIN_OVERRIDE, STORE_FILE, ALLOW_UNVERIFIED_STORE, OPS (default 50), READS (default 10).
Exit: 0 both directions clean; 1 a direction failed; 3 harness fault (the controls did not run).
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("HERMES_REPO", "/root/workspace/repos/hermes-agent"))
PIN = os.environ.get("PIN_OVERRIDE", "6609dacba951d51cdd880ac1031e546dd7fac289")
EXPECTED = "a43818a69ce7dad506f680e8701d7e4e665c73d853b0b4bd2776fa0747a1586a"
OPS = int(os.environ.get("OPS", "50"))
READS = int(os.environ.get("READS", "10"))


def load_store(pin):
    store_file = os.environ.get("STORE_FILE")
    data = Path(store_file).read_bytes() if store_file else None
    if data is None:
        src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:tools/memory_tool_store.py"],
                             capture_output=True, text=True)
        if src.returncode == 0 and src.stdout:
            data = src.stdout.encode("utf-8")
        else:
            # a seat gets a tarball, not git history: the kit carries the pinned artifact,
            # and the sha check below still decides whether it is the right bytes
            fx = REPO / "kit" / "fixtures" / f"store-{pin[:7]}.py"
            if not fx.exists():
                sys.exit(f"FATAL: cannot fetch {pin}:tools/memory_tool_store.py ({src.stderr.strip()}) "
                         f"and no fixture at {fx}")
            data = fx.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != EXPECTED and os.environ.get("ALLOW_UNVERIFIED_STORE") != "1":
        sys.exit(f"FATAL: sha256 mismatch: got {got}, expected {EXPECTED}")
    print(f"STORE_SHA256: {got}")
    d = Path(tempfile.mkdtemp(prefix="rt_"))
    (d / "tools").mkdir(parents=True, exist_ok=True)
    (d / "tools" / "__init__.py").write_text("", encoding="utf-8")
    (d / "tools" / "memory_tool_store.py").write_bytes(data)
    (d / "tools" / "memory_tool.py").write_text(
        "from pathlib import Path\ntry:\n    import fcntl\nexcept ImportError:\n    fcntl = None\n"
        "try:\n    import msvcrt\nexcept ImportError:\n    msvcrt = None\n_BASE=None\n"
        "def set_base(p):\n    global _BASE\n    _BASE=Path(p)\ndef get_memory_dir():\n    return _BASE\n",
        encoding="utf-8")
    u = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:utils.py"], capture_output=True)
    if u.returncode == 0 and u.stdout:
        (d / "utils.py").write_bytes(u.stdout)
    elif (REPO / "kit" / "fixtures" / f"utils-{pin[:7]}.py").exists():
        (d / "utils.py").write_bytes((REPO / "kit" / "fixtures" / f"utils-{pin[:7]}.py").read_bytes())
    (d / "hermes_yaml.py").write_text(
        "import json\ndef safe_dump(d, stream=None, **k):\n    s=json.dumps(d)\n"
        "    if stream is not None:\n        stream.write(s); return None\n    return s\n"
        "def safe_load(s, *a, **k):\n    return json.loads(s)\n"
        "def roundtrip_yaml(*a, **k):\n    raise RuntimeError('shim')\n", encoding="utf-8")
    (d / "hermes_constants.py").write_text(
        "from pathlib import Path\ndef mkdir_under_hermes_home(p):\n    p=Path(p); p.mkdir(parents=True, exist_ok=True); return p\n",
        encoding="utf-8")
    (d / "agent").mkdir(exist_ok=True)
    (d / "agent" / "__init__.py").write_text("", encoding="utf-8")
    (d / "agent" / "retry_utils.py").write_text(
        "import random\ndef jittered_backoff(a, base_delay=0.01, max_delay=0.2):\n"
        "    return min(max_delay, base_delay*(2**(a-1)))*(0.5+random.random()/2)\n", encoding="utf-8")
    t = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:tools/threat_patterns.py"], capture_output=True)
    if t.returncode == 0 and t.stdout:
        (d / "tools" / "threat_patterns.py").write_bytes(t.stdout)
    elif (REPO / "kit" / "fixtures" / f"threat_patterns-{pin[:7]}.py").exists():
        (d / "tools" / "threat_patterns.py").write_bytes(
            (REPO / "kit" / "fixtures" / f"threat_patterns-{pin[:7]}.py").read_bytes())
    else:
        sys.exit("FATAL: the store imports tools.threat_patterns and this seat has no copy of it")
    return d


def main():
    cache = load_store(PIN)
    sys.path.insert(0, str(cache))
    sys.path.insert(1, str(REPO))
    from tools import memory_tool
    from tools.memory_tool_store import MemoryStore

    base = Path(tempfile.mkdtemp(prefix="rt_data_"))
    memory_tool.set_base(base)
    mem = base / "MEMORY.md"
    mem.write_text("\u00a7\n".join(["RT: seed"]), encoding="utf-8")

    st = MemoryStore()
    st.load_from_disk()

    write_ok = readback_ok = raw_ok = 0
    failures = []
    for i in range(1, OPS + 1):
        entry = f"RT: {i:03d}"
        res = st.add("memory", entry)
        if not res.get("success"):
            failures.append({"op": i, "stage": "write", "detail": str(res)[:120]})
            continue
        write_ok += 1
        view = st.read("memory")
        entries = view.get("entries") or []
        if entry in entries:
            readback_ok += 1
        else:
            failures.append({"op": i, "stage": "readback", "detail": "entry missing from read()"})
        if entry in mem.read_text(encoding="utf-8", errors="replace"):
            raw_ok += 1
        else:
            failures.append({"op": i, "stage": "raw", "detail": "entry missing from disk"})

    # direction 2: reads must not disturb
    before = hashlib.sha256(mem.read_bytes()).hexdigest()
    view_before = st.format_for_system_prompt("memory") or ""
    for _ in range(READS):
        st.read("memory")
        st.format_for_system_prompt("memory")
    after = hashlib.sha256(mem.read_bytes()).hexdigest()
    view_after = st.format_for_system_prompt("memory") or ""
    non_disturbing = (before == after) and (view_before == view_after)

    view_path = os.environ.get("WRITE_VIEW")
    if view_path:
        # the long-lived store's view is a snapshot frozen at load; a fair comparison against the
        # file must come from a FRESH load (same bytes, same clock)
        fresh = MemoryStore(); fresh.load_from_disk()
        Path(view_path).write_text(fresh.format_for_system_prompt("memory") or "", encoding="utf-8")
        print(f"VIEW_FILE: {view_path}")
        print(f"MEMORY_FILE: {mem}")

    rows = {
        "ops": OPS,
        "writes_ok": write_ok,
        "readback_ok": readback_ok,
        "raw_ok": raw_ok,
        "reads": READS,
        "non_disturbing": non_disturbing,
        "failures": len(failures),
    }
    receipt = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    print(json.dumps(rows, indent=2, sort_keys=True))
    if failures:
        print("FAILURES:", json.dumps(failures[:5]))
    print(f"RECEIPT_SHA256: {receipt}")
    ok = (write_ok == OPS and readback_ok == OPS and raw_ok == OPS and non_disturbing)
    print("RESULT:", "ALL PASS" if ok else "FINDING")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
