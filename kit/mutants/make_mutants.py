#!/usr/bin/env python3
"""Generate the store mutants from the PINNED store — every edit asserted.

The battery in ../run-attack-battery.sh runs the instrument against each of these and
asserts a declared verdict. A mutant that silently fails to apply is worse than no
mutant, so every substitution asserts its needle count first.

Usage:
    python3 kit/mutants/make_mutants.py [--out DIR]
    HERMES_REPO=... PIN_OVERRIDE=... python3 kit/mutants/make_mutants.py
"""
import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(os.environ.get("HERMES_REPO", "/root/workspace/repos/hermes-agent"))
PIN = os.environ.get("PIN_OVERRIDE", "6609dacba951d51cdd880ac1031e546dd7fac289")


def source() -> str:
    src = os.environ.get("SRC_STORE")
    if src:
        return Path(src).read_text(encoding="utf-8")
    out = subprocess.run(["git", "-C", str(REPO), "show", f"{PIN}:tools/memory_tool_store.py"],
                         capture_output=True, text=True)
    if out.returncode == 0 and out.stdout:
        return out.stdout
    # a seat receives a tarball, not git history: use the pinned fixture, and still verify it
    fixture = REPO / "kit" / "fixtures" / f"store-{PIN[:7]}.py"
    if not fixture.exists():
        sys.exit(f"FATAL: cannot read {PIN}:tools/memory_tool_store.py ({out.stderr.strip()}) "
                 f"and no fixture at {fixture}")
    data = fixture.read_text(encoding="utf-8")
    got = hashlib.sha256(data.encode("utf-8")).hexdigest()
    want = os.environ.get("EXPECTED_STORE_SHA256",
                          "a43818a69ce7dad506f680e8701d7e4e665c73d853b0b4bd2776fa0747a1586a")
    if got != want:
        sys.exit(f"FATAL: fixture sha256 mismatch: got {got}, expected {want}")
    return data


SNAP = '''            self._system_prompt_snapshot[target] = self._render_block(
                target, [_sanitize_entry(e, path.name) for e in entries])'''

LOAD_BODY = '''        for target in ("memory", "user"):
            path = self._path_for(target)
            from hermes_constants import mkdir_under_hermes_home

            mkdir_under_hermes_home(path.parent)
            # Deduplicate (order-preserving, first occurrence wins).
            entries = list(dict.fromkeys(self._read_file(path)))
            self._set_entries(target, entries)'''

READ_DOC = ("inventory accessor; failure responses no longer echo ``current_entries``.")

# name -> (needle, replacement, expected verdict in the battery)
MUTANTS = {
    # (a) the snapshot the oracle reads is never refreshed: writes still work.
    "store_noop.py": (SNAP, '''            # MUTANT(a): load_from_disk is a no-op on the READ path.
            pass'''),
    # (b) non-idempotent read: every load appends a unique marker.
    "store_append.py": (SNAP, '''            # MUTANT(b): non-idempotent read — append on every load.
            global _MUTANT_LOADS
            _MUTANT_LOADS += 1
            self._system_prompt_snapshot[target] = self._render_block(
                target, [_sanitize_entry(e, path.name) for e in entries]
            ) + f"\\nMUTANT-LOAD-{_MUTANT_LOADS}"'''),
    # (c2) one byte differs, behaviour identical: only the sha gate can catch it.
    "store_benignflip.py": (READ_DOC, READ_DOC[:-1] + "!"),
    # (f) the REAL read() API lies: the entrypoint the instrument used to skip entirely.
    "store_brokenread.py": (f'''        {READ_DOC}"""
        path = self._path_for(target)
        with self._file_lock(path):''',
                            f'''        {READ_DOC}"""
        # MUTANT(f): read() always claims empty.
        return {{"success": True, "target": target, "entries": [], "blocked": [], "usage": "0%"}}
        path = self._path_for(target)
        with self._file_lock(path):'''),
    # (h) silently drops one class of entries from the prompt view.
    "store_droppingK.py": ('''        return self._system_prompt_snapshot.get(target, "") or None''',
                           '''        # MUTANT(h): drop every K: entry from the view.
        _snap = self._system_prompt_snapshot.get(target, "") or None
        if _snap:
            _snap = "\\n".join(ln for ln in _snap.split("\\n") if not ln.startswith("K:"))
        return _snap or None'''),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    src = source()

    for name, (needle, repl) in MUTANTS.items():
        n = src.count(needle)
        if n != 1:
            sys.exit(f"FATAL: {name}: needle appears {n} time(s), expected 1 — the pin moved?")
        text = src.replace(needle, repl, 1)
        compile(text, name, "exec")  # a mutant that does not compile is not a mutant
        if name == "store_append.py":
            text = "_MUTANT_LOADS = 0\n" + text
        (out / name).write_text(text, encoding="utf-8")

    # one byte flipped inside the same docstring: identical behaviour, different bytes
    raw = bytearray(src.encode())
    i = src.index(READ_DOC)
    raw[i + len(READ_DOC) - 1] = ord("!")
    (out / "store_onebyteflip.py").write_bytes(bytes(raw))

    print(f"source: {PIN}:tools/memory_tool_store.py ({len(src.encode())} bytes)")
    for p in sorted(out.glob("store_*.py")):
        print(f"  {p.name:26} {hashlib.sha256(p.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
