#!/usr/bin/env python3
"""load-bearing-scan — what compaction must never eat, and what it already ate.

Two counts, both cheap:

1. **Load-bearing references** — handles (sha256 prefixes, commit ids, receipt digests)
   that appear in two or more files. A handle cited by another document is load-bearing:
   compacting its definition breaks a citation. These are the entries a fold must keep
   verbatim.

2. **Stale pruning markers** — `SKILL_PRUNED` (or `[SKILL_PRUNED: ...]`) placeholders.
   Each one names a skill; if that skill exists, the marker is *recoverable* (reload it);
   if it does not, the marker is a dangling citation and the content is gone.

This is the measurement for the reframed-harvest row 3: compression must not eat the
load-bearing, and the count of markers that resolve to nothing is the metric.

Usage:
    python3 kit/load-bearing-scan.py --text DIR [--text DIR ...] [--skills DIR] [--json]

Exit: 0 always (it is a report). Use --fail-on-stale to exit 1 when dangling markers exist.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HANDLE = re.compile(r"\b([0-9a-f]{16,64})\b")
PRUNED = re.compile(r"\[SKILL_PRUNED[^\]]*\]", re.IGNORECASE)
NAME_IN = re.compile(r"name=['\"]([^'\"]+)['\"]")


def files_under(dirs):
    for d in dirs:
        p = Path(d)
        if p.is_file():
            yield p
            continue
        for f in sorted(p.rglob("*")):
            if f.is_file() and f.suffix in {".md", ".txt", ".json", ".py", ".sh", ".log", ".yaml", ".yml"}:
                yield f


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="append", default=[], help="file or directory to scan (repeatable)")
    ap.add_argument("--skills", default="/root/.hermes/skills", help="skills root for marker resolution")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fail-on-stale", action="store_true")
    args = ap.parse_args()
    if not args.text:
        ap.error("at least one --text is required")

    handle_files = defaultdict(set)
    markers = []
    scanned = 0
    for f in files_under(args.text):
        try:
            body = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        scanned += 1
        for h in HANDLE.findall(body):
            handle_files[h].add(str(f))
        for m in PRUNED.finditer(body):
            nm = NAME_IN.search(m.group(0))
            markers.append({"file": str(f), "skill": (nm.group(1) if nm else "").strip()})

    skills_root = Path(args.skills)
    skill_names = {p.parent.name for p in skills_root.rglob("SKILL.md")} if skills_root.exists() else set()
    for m in markers:
        m["resolvable"] = bool(m["skill"]) and m["skill"] in skill_names

    load_bearing = {h: sorted(v) for h, v in handle_files.items() if len(v) >= 2}
    dangling = [m for m in markers if not m["resolvable"]]
    report = {
        "files_scanned": scanned,
        "handles_seen": len(handle_files),
        "load_bearing_handles": len(load_bearing),
        "markers_total": len(markers),
        "markers_resolvable": len(markers) - len(dangling),
        "markers_dangling": len(dangling),
        "dangling_examples": dangling[:5],
        "top_load_bearing": sorted(load_bearing.items(), key=lambda kv: -len(kv[1]))[:5],
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"files scanned        : {report['files_scanned']}")
        print(f"handles seen         : {report['handles_seen']}")
        print(f"load-bearing (>=2)   : {report['load_bearing_handles']}")
        print(f"pruning markers      : {report['markers_total']} ({report['markers_resolvable']} resolvable, {report['markers_dangling']} dangling)")
        for m in dangling[:5]:
            print(f"  DANGLING {m['file']}: skill={m['skill'] or '?'}")
    if args.fail_on_stale and dangling:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
