"""attest.py - remote attestation for etym-os.

Single-machine self-attestation answers "has this machine changed?"  This answers the question
that actually matters between machines:

    machine A states what it is, as one digest.
    machine B decides whether that statement is (a) internally consistent, and
    (b) matches a digest B was told to expect, independently of A's say-so.

The digest covers the machine's own bytes and its record: every file at the root, every engine's
exact code, the ledger head and length, and the runtime identity. Deterministic - sorted names,
no timestamps, no randomness - so the same machine yields the same value twice and a changed
machine cannot.

Verification is deliberately strict about one thing: the digest is RECOMPUTED from the manifest by
the verifier, never taken from the field the broadcaster supplies. A machine that lies about its
files still passes step (a); it fails step (b) the moment the expected digest is one it cannot
reproduce. That is the whole point.

MicroPython-compatible: no f-strings, no annotations, uhashlib/ujson with fallbacks.
"""

try:
    import uhashlib as _h
except ImportError:
    import hashlib as _h

try:
    import ujson as _json
except ImportError:
    import json as _json

import os


def _hex(d):
    return "".join(["%02x" % b for b in d])


def sha_bytes(data):
    h = _h.sha256()
    h.update(data)
    return _hex(h.digest())


def file_digest(path):
    """sha256 and length of a file, chunked so large modules never spike the heap."""
    try:
        f = open(path, "rb")
    except OSError:
        return None, None
    try:
        h = _h.sha256()
        n = 0
        while True:
            b = f.read(256)
            if not b:
                break
            n += len(b)
            h.update(b)
        return _hex(h.digest()), n
    finally:
        f.close()


def _identity():
    parts = []
    try:
        import sys
        parts.append("version:" + str(sys.version))
        try:
            parts.append("mpy:" + str(getattr(sys.implementation, "_mpy", "n/a")))
        except Exception:
            parts.append("mpy:n/a")
    except Exception:
        parts.append("version:unknown")
    try:
        import machine as _m
        parts.append("uid:" + _hex(_m.unique_id()))
    except Exception:
        parts.append("uid:host")
    return parts


def build(root="/", ledger="/fs/ledger.jsonl", engine_names=("ark_port", "logos_port", "seq",
                                                             "coreutils", "etym_shell")):
    """Produce the manifest and its digest. The manifest is portable; the digest binds it."""
    names = []
    dirs = []
    try:
        listing = os.listdir(root)
    except OSError:
        listing = []
    for name in listing:
        p = root + ("" if root.endswith("/") else "/") + name
        try:
            f = open(p, "rb")
            f.close()
            names.append(name)
        except OSError:
            dirs.append(name)
    names.sort()

    files = []
    for name in names:
        p = root + ("" if root.endswith("/") else "/") + name
        d, size = file_digest(p)
        files.append([name, size, d])

    head = "0" * 64
    count = 0
    try:
        import seq
        entries = seq.read_ledger(ledger)
        count = len(entries)
        if entries:
            # The ledger writes entries as {seq, prev, type, payload, hash}; an older writer used
            # "digest". Reading only "digest" left head EMPTY on every record this build produces,
            # so the manifest never bound to the record's head - attestation looked fine while
            # attesting no head at all. Accept whichever the entry carries.
            last = entries[-1]
            head = last.get("hash") or last.get("digest") or ""
    except Exception:
        pass

    engines = []
    for mod in engine_names:
        for ext in (".py", ".mpy"):
            d, _s = file_digest(root + ("" if root.endswith("/") else "/") + mod + ext)
            if d:
                engines.append([mod + ext, d])
                break

    manifest = {
        "files": files,
        "dirs": sorted(dirs),
        "engines": engines,
        "ledger": {"head": head, "entries": count},
        "identity": _identity(),
    }
    digest = digest_of(manifest)
    return manifest, digest


def canonical(manifest):
    """Canonical JSON for hashing: sorted keys, no whitespace, RAW UTF-8.

    Delegates to ark_port.canon so the attestation digest uses the SAME canonical rule as the
    ledger. Measured why this matters: the previous implementation was
    `_json.dumps(manifest).replace(" ", "")`, which is not canonical across runtimes.

      - MicroPython's ujson has no sort_keys and orders keys by hash, while CPython preserves
        insertion order;
      - CPython escapes non-ASCII to \\uXXXX by default while ujson emits raw UTF-8.

    So identical content hashed differently: the same Chinese text gave 82cc87c4… on the machine
    and 1accbfe9… under CPython, which means a CPython reader could not verify a machine's
    attestation at all. Two real boards also rejected each other's digests for the same reason.
    The fallback keeps the old behaviour only so a missing ark_port degrades rather than crashes.
    """
    try:
        import ark_port
    except Exception:
        # A silent fallback here is worse than a failure: it produced digests that disagreed with
        # every other runtime while still reporting OK. An attestation that cannot canonicalise
        # portably must say so.
        raise OSError("attest.canonical needs ark_port for portable canonicalisation")
    return ark_port.canon(manifest)


def digest_of(manifest):
    return sha_bytes(canonical(manifest).encode())


def verify(manifest, expected=None):
    """Recompute from the manifest. Returns (ok, reason).

    expected=None means "is this internally consistent?" - which is checkable by anyone.
    expected=<digest> means "is this the machine I expect?" - the only form that resists a
    broadcaster lying, because the digest is recomputed here, not read from their field.
    """
    recomputed = digest_of(manifest)
    if expected is not None:
        exp = str(expected).strip().lower()
        if recomputed != exp:
            return False, "DIGEST MISMATCH: manifest gives " + recomputed[:16] + ", expected " + exp[:16]
    try:
        for row in manifest.get("files", []):
            if len(row) != 3:
                return False, "MALFORMED file row: " + str(row)[:60]
        if "ledger" not in manifest:
            return False, "MALFORMED: no ledger section"
        if manifest["ledger"].get("head") is None:
            return False, "MALFORMED: ledger head missing"
    except Exception as e:
        return False, "MALFORMED manifest: " + type(e).__name__ + ": " + str(e)
    return True, "OK: " + recomputed[:16] + " (" + str(len(manifest.get("files", []))) + " files, ledger " + \
        str(manifest.get("ledger", {}).get("entries")) + ")"
