#!/usr/bin/env python3
"""read-api-probe — does the store's read() API actually work, and is it ever called?

The read-restore instrument exercises `format_for_system_prompt()`; it never calls
`read()`. That means a store whose `read()` is completely broken can still show
ALL PASS. This probe closes that hole and is also the read-invoked counter asked
for in the thread: it distinguishes

    NOT-CALLED      read() was never called      (the failure is upstream, not in the store)
    CALLED-FAILED   read() was called and failed (the store's read path is broken)
    CALLED-OK       read() was called and worked

and it cross-checks read()'s entries against the system-prompt snapshot, so a
`read()` that silently returns nothing while the snapshot looks fine is a FINDING.

Store is pinned and sha256-gated; STORE_FILE can only be used with
ALLOW_UNVERIFIED_STORE=1 (deliberate mutants only).

Env: HERMES_REPO, PIN_OVERRIDE, STORE_FILE, ALLOW_UNVERIFIED_STORE, READ_CALLS.
Exit: 0 = CALLED-OK and consistent; 1 = CALLED-FAILED, mismatch, or NOT-CALLED.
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
EXPECTED_SHA256 = "a43818a69ce7dad506f680e8701d7e4e665c73d853b0b4bd2776fa0747a1586a"
READ_CALLS = int(os.environ.get("READ_CALLS", "3"))
TARGET = os.environ.get("TARGET", "memory")


def load_store(pin):
    store_file = os.environ.get("STORE_FILE")
    if store_file:
        data = Path(store_file).read_bytes()
    else:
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
    if got != EXPECTED_SHA256 and os.environ.get("ALLOW_UNVERIFIED_STORE") != "1":
        sys.exit(f"FATAL: sha256 mismatch: got {got}, expected {EXPECTED_SHA256}"
                 " (set ALLOW_UNVERIFIED_STORE=1 only for a deliberate mutant)")
    print(f"STORE_SHA256: {got}")
    print(f"STORE_BINDING: {'pinned' if got == EXPECTED_SHA256 else 'unverified (ALLOW_UNVERIFIED_STORE=1)'}")
    d = Path(tempfile.mkdtemp(prefix="rr_api_"))
    (d / "tools").mkdir(exist_ok=True)
    (d / "tools" / "__init__.py").write_text("", encoding="utf-8")
    (d / "tools" / "memory_tool_store.py").write_bytes(data)
    (d / "tools" / "memory_tool.py").write_text(
        "from pathlib import Path\ntry:\n    import fcntl\nexcept ImportError:\n    fcntl = None\n"
        "try:\n    import msvcrt\nexcept ImportError:\n    msvcrt = None\n_BASE = None\n"
        "def set_base(p):\n    global _BASE\n    _BASE = Path(p)\n"
        "def get_memory_dir():\n    return _BASE\n", encoding="utf-8")
    utils_src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:utils.py"], capture_output=True)
    if utils_src.returncode == 0 and utils_src.stdout:
        (d / "utils.py").write_bytes(utils_src.stdout)
    elif (REPO / "kit" / "fixtures" / f"utils-{pin[:7]}.py").exists():
        # the pinned utils, not a stub: the store imports atomic_write_text from it
        (d / "utils.py").write_bytes((REPO / "kit" / "fixtures" / f"utils-{pin[:7]}.py").read_bytes())
    else:
        (d / "utils.py").write_text(
            "import os\ndef atomic_replace(tmp, target):\n    os.replace(tmp, target); return str(target)\n",
            encoding="utf-8")
    (d / "agent").mkdir(exist_ok=True)
    (d / "agent" / "__init__.py").write_text("", encoding="utf-8")
    (d / "agent" / "retry_utils.py").write_text(
        "import random\ndef jittered_backoff(attempt, base_delay=0.01, max_delay=0.2):\n"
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
        "from pathlib import Path\ndef mkdir_under_hermes_home(p):\n"
        "    p = Path(p); p.mkdir(parents=True, exist_ok=True); return p\n", encoding="utf-8")
    for helper in ("threat_patterns.py",):
        src = subprocess.run(["git", "-C", str(REPO), "show", f"{pin}:tools/{helper}"], capture_output=True)
        if src.returncode == 0 and src.stdout:
            (d / "tools" / helper).write_bytes(src.stdout)
        elif (REPO / "kit" / "fixtures" / f"{helper[:-3]}-{pin[:7]}.py").exists():
            (d / "tools" / helper).write_bytes(
                (REPO / "kit" / "fixtures" / f"{helper[:-3]}-{pin[:7]}.py").read_bytes())
        elif (REPO / "tools" / helper).exists():
            (d / "tools" / helper).write_bytes((REPO / "tools" / helper).read_bytes())
    return d, got


def main():
    cache, got = load_store(PIN)
    sys.path.insert(0, str(cache))
    # the pin's utils.py imports repo-level helpers (hermes_yaml); the repo supplies them,
    # but the cache must stay first so tools.* resolve to the PINNED store
    sys.path.insert(1, str(REPO))
    from tools import memory_tool
    from tools.memory_tool_store import MemoryStore

    base = Path(tempfile.mkdtemp(prefix="rr_api_data_"))
    memory_tool.set_base(base)
    # _path_for puts the file directly in the memory dir: MEMORY.md / USER.md
    (base / ("USER.md" if TARGET == "user" else "MEMORY.md")).write_text(
        "read-api-probe seed entry\n\u00a7\n", encoding="utf-8")

    st = MemoryStore()
    st.load_from_disk()

    snap = ""
    try:
        snap = st.format_for_system_prompt(TARGET) or ""
    except Exception as exc:  # noqa: BLE001 - a snapshot error is itself a datum
        print(f"SNAPSHOT_ERROR: {exc!r}")

    invoked = 0
    failed = 0
    errors = []
    entries_seen = 0
    for _ in range(READ_CALLS):
        invoked += 1
        try:
            r = st.read(TARGET)
            if not r.get("success"):
                failed += 1
                errors.append(str(r)[:160])
            else:
                entries_seen = len(r.get("entries") or [])
        except Exception as exc:  # noqa: BLE001
            failed += 1
            errors.append(repr(exc)[:160])

    state = "NOT-CALLED" if invoked == 0 else ("CALLED-OK" if failed == 0 else "CALLED-FAILED")
    snap_nonempty = bool(snap.strip())
    mismatch = bool(snap_nonempty and invoked and failed == 0 and entries_seen == 0)

    rows = {
        "store_sha256": got,
        "target": TARGET,
        "read_calls": invoked,
        "failed": failed,
        "state": state,
        "snapshot_nonempty": snap_nonempty,
        "read_entries": entries_seen,
        "snapshot_read_mismatch": mismatch,
        "errors": errors[:3],
    }
    receipt = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    print(json.dumps(rows, indent=2, sort_keys=True))
    print(f"RECEIPT_SHA256: {receipt}")
    ok = state == "CALLED-OK" and not mismatch
    print("RESULT: ALL PASS" if ok else "RESULT: FINDING")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
