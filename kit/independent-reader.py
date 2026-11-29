#!/usr/bin/env python3
"""independent-reader — a second implementation that reads the same file.

The k-of-n agreement we have is sixteen *runs* of one implementation. That protects against environment
error (libc, arch, scheduler) and does nothing against a design fault shared by every seat. This reader is
the diversity axis: it parses MEMORY.md/USER.md from scratch — no import of tools.memory_tool_store, no
shared helper — and produces its own entry list and digest.

Two modes:
    independent-reader.py --file MEMORY.md                 # parse and report
    independent-reader.py --file MEMORY.md --compare view.txt   # compare with the store's rendered view

Comparison is on *normalized entries*: split on the delimiter, strip, drop blanks, dedupe first-occurrence.
That is the same normalization the store applies before rendering, so a benign store must agree exactly.
Any disagreement is a design fault in one of the two implementations — which is the whole point.

Exit: 0 agree (or no comparison requested); 1 disagree.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

DELIM = "\n\u00a7\n"


def strip_header(text: str) -> str:
    """The store renders a rule/title/rule header before the entries. The FORMAT is part of the
    contract; strip it without importing anything from the store."""
    if not text.lstrip().startswith("\u2550"):
        return text
    lines = text.split("\n")
    rules = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s and set(s) == {"\u2550"}:
            rules += 1
            if rules == 2:
                return "\n".join(lines[i + 1:])
    return text


def parse_entries(text: str) -> list[str]:
    """Deliberately naive: split, strip, drop blanks, dedupe (first occurrence wins)."""
    raw = [part.strip() for part in strip_header(text).split("\u00a7")]
    out: list[str] = []
    seen: set[str] = set()
    for e in raw:
        if not e or e in seen:
            continue
        seen.add(e)
        out.append(e)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--compare", help="file holding the store's rendered view")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    p = Path(args.file)
    text = p.read_text(encoding="utf-8", errors="replace")
    mine = parse_entries(text)
    my_hashes = [hashlib.sha256(e.encode()).hexdigest()[:16] for e in mine]
    my_digest = hashlib.sha256("\n".join(my_hashes).encode()).hexdigest()

    result = {
        "file": str(p),
        "file_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        "entries": len(mine),
        "entries_digest": my_digest,
        "entry_hashes": my_hashes,
    }

    their_digest = ""
    if args.compare:
        view = Path(args.compare).read_text(encoding="utf-8", errors="replace")
        theirs = parse_entries(view)
        their_hashes = [hashlib.sha256(e.encode()).hexdigest()[:16] for e in theirs]
        their_digest = hashlib.sha256("\n".join(their_hashes).encode()).hexdigest()
        result["store_entries"] = len(theirs)
        result["store_entries_digest"] = their_digest
        result["agree"] = (my_digest == their_digest and len(mine) == len(theirs))
        if not result["agree"]:
            only_mine = [h for h in my_hashes if h not in their_hashes]
            only_theirs = [h for h in their_hashes if h not in my_hashes]
            result["independent_only"] = only_mine[:5]
            result["store_only"] = only_theirs[:5]

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"file            : {result['file']}")
        print(f"file sha256     : {result['file_sha256'][:16]}…")
        print(f"entries (mine)  : {result['entries']}  digest {my_digest[:16]}…")
        if args.compare:
            print(f"entries (store) : {result['store_entries']}  digest {their_digest[:16]}…")
            print(f"AGREE           : {result['agree']}")
            if not result["agree"]:
                print(f"  independent-only : {result.get('independent_only')}")
                print(f"  store-only       : {result.get('store_only')}")
    return 0 if result.get("agree", True) else 1


if __name__ == "__main__":
    sys.exit(main())
