"""One manifest, one digest, every runtime.

The manifest deliberately contains non-ASCII text: canonicalisation is where portability breaks,
because MicroPython's ujson emits raw UTF-8 with no sort_keys while CPython escapes to \\uXXXX and
preserves insertion order. If two runtimes disagree here, a record written on one cannot be
verified on the other.

Exit code is the assertion: 0 only when the digest matches the value measured across the lab.
"""
import os
import platform
import sys

# os.path.dirname, not rsplit("/"): __file__ uses backslashes on Windows, and Windows is one of the
# runners under test - a path bug here would fail the job for a reason unrelated to the digest.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# A Windows console defaults to cp1252, so printing the canonical JSON (which carries the Chinese
# note) raises UnicodeEncodeError BEFORE the assertion is even reached. Measured on windows-latest:
# the digest was correct and the job still failed. Force UTF-8 on stdout and never let a reporting
# limitation masquerade as a record mismatch.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    pass

import attest

EXPECTED = "21e4ae64a940a04e4a60f7317fdaa540d8e1b52f51a3d79c692fba9824158bf3"

MANIFEST = {
    "files": [],
    "dirs": ["fs"],
    "engines": [],
    "ledger": {"head": "e2e489b2117aa3bd", "entries": 1},
    "identity": ["version:MicroPython v1.30.0", "uid:e05a1bac335c"],
    "note": "\u673a\u5668\u4fdd\u6301\u8bb0\u5f55",
}

digest = attest.digest_of(MANIFEST)
print("SEAT      %s %s" % (platform.system(), platform.machine()))
print("RUNTIME   %s" % " ".join(sys.version.split()[:1]))
print("CANONICAL %s" % attest.canonical(MANIFEST))
print("DIGEST    %s" % digest)
print("EXPECTED  %s" % EXPECTED)
print("MATCH     %s" % (digest == EXPECTED))
sys.exit(0 if digest == EXPECTED else 1)
