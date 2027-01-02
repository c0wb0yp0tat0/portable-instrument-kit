"""seq.py - a deterministic scan-cycle sequencer in MicroPython.

Models the PLC shape: a fixed-order cycle over HOPs, each of which produces a digest-bound receipt.
The I/O image is the LEDGER, not RAM: every entry binds the previous entry's digest, so the durable
record is the state and a power loss costs the current hop, not the history.

Hops, in fixed order, every cycle:
    1 READ     take one input record
    2 CANON    canonicalise it (sorted keys, no whitespace)
    3 HASH     sha256 over the canonical form
    4 RECORD   append an entry binding (prev_digest, digest, canon) to the ledger
    5 VERIFY   re-walk the whole chain and confirm every link
    6 RESPOND  emit the hop receipt as one JSON line

MicroPython-compatible: no f-strings, no os.path, no dataclasses, ujson/uhashlib only.
"""
try:
    import ujson as _json
except ImportError:
    import json as _json

try:
    import uhashlib as _hashlib
except ImportError:
    import hashlib as _hashlib


def _hexdigest(h):
    """Portable: CPython has .hexdigest(), MicroPython's uhashlib does not."""
    try:
        return h.hexdigest()
    except AttributeError:
        try:
            import ubinascii as _b
        except ImportError:
            import binascii as _b
        return _b.hexlify(h.digest()).decode()


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return _hexdigest(_hashlib.sha256(data))


def canon(obj):
    """Deterministic serialisation: sorted keys, no insignificant whitespace.

    Deliberately small and explicit rather than relying on json.dumps(sort_keys=True), because
    MicroPython's ujson does not guarantee key order and the canonical form is the contract.
    """
    if isinstance(obj, dict):
        parts = []
        for k in sorted(obj.keys()):
            parts.append(_jstr(str(k)) + ":" + canon(obj[k]))
        return "{" + ",".join(parts) + "}"
    if isinstance(obj, (list, tuple)):
        return "[" + ",".join(canon(v) for v in obj) + "]"
    if obj is True:
        return "true"
    if obj is False:
        return "false"
    if obj is None:
        return "null"
    if isinstance(obj, (int, float)):
        return str(obj)
    return _jstr(str(obj))


def _jstr(s):
    out = ['"']
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


# ---------------------------------------------------------------- the ledger (the I/O image)

def read_ledger(path):
    """Load the whole ledger. A missing file is the genesis state, not an error."""
    entries = []
    try:
        f = open(path, "r")
    except OSError:
        return entries
    try:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(_json.loads(line))
            except Exception:
                # A torn final line is what a power loss mid-append looks like.
                # Report it rather than silently dropping it.
                entries.append({"torn": line})
    finally:
        f.close()
    return entries


def append_entry(path, entry):
    f = open(path, "a")
    try:
        f.write(canon(entry) + "\n")
    finally:
        f.close()


def verify_chain(entries):
    """Re-walk the chain. Returns (ok, detail).

    Every entry must bind the previous entry's digest. A tampered entry breaks its own digest;
    a removed or reordered entry breaks the prev link of its successor.
    """
    prev = "0" * 64
    for i, e in enumerate(entries):
        if "torn" in e:
            return False, "entry %d is torn (incomplete append)" % i
        recomputed = sha256_hex(e.get("canon", ""))
        if recomputed != e.get("digest"):
            return False, "entry %d digest mismatch (tampered)" % i
        if e.get("prev") != prev:
            return False, "entry %d prev-link broken (removed or reordered)" % i
        prev = recomputed
    return True, "chain ok, %d entries, head %s" % (len(entries), prev[:12])


# ---------------------------------------------------------------- the scan cycle

def scan_once(ledger_path, record, cycle_no):
    """One full cycle: the six hops, in order, each observable."""
    receipt = {"cycle": cycle_no}

    # 1 READ
    receipt["hop_read"] = record

    # 2 CANON
    c = canon(record)
    receipt["canon"] = c

    # 3 HASH
    digest = sha256_hex(c)
    receipt["digest"] = digest

    # 4 RECORD - bind to the previous head, so the chain carries the history
    entries = read_ledger(ledger_path)
    prev = entries[-1]["digest"] if entries and "digest" in entries[-1] else "0" * 64
    entry = {"cycle": cycle_no, "prev": prev, "digest": digest, "canon": c}
    append_entry(ledger_path, entry)
    receipt["prev"] = prev[:12]

    # 5 VERIFY - every cycle re-walks the whole chain; the record is checked, not trusted
    entries = read_ledger(ledger_path)
    ok, detail = verify_chain(entries)
    receipt["chain_ok"] = ok
    receipt["chain_detail"] = detail

    # 6 RESPOND
    return receipt


def run(ledger_path, records):
    receipts = []
    for i, rec in enumerate(records, 1):
        receipts.append(scan_once(ledger_path, rec, i))
    return receipts
