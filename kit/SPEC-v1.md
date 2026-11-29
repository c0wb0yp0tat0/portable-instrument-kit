# SPEC v1.0 — the core that survived every correction (2026-11-29)

Ten corrections in one day is not progress, it is oscillation. This file freezes the subset that **survived all of
them** and declares everything else an extension. Nothing here is new; it is the residue.

## The core (frozen)

1. **Pinned subject, sha-gated on every path.** The bytes measured are identified by hash, the gate applies to the
   override path too, and a deliberate mutant must say so loudly (`ALLOW_UNVERIFIED=1`).
2. **Declared rule before the run.** Every case carries the verdict it MUST produce. A judgement made after the run is
   not a test, it is a reaction.
3. **Two-signal verdict.** A failure is `FINDING` only if the same harness passes against the pinned control;
   otherwise `HARNESS-FAULT`, with its own exit code. Never publish a single-signal defect.
4. **Receipt binds what was measured** — subject hash, depth (cycles), seat, artifact hash, and the result digest.
   A receipt that hardcodes the expected value proves nothing.
5. **Denominators on every rate** (`cell_n`), and paired within-item differences instead of pooled ones.
6. **A profile, not a verdict.** The verdict names which rows fired; the vector is the result.
7. **Derive, never store.** Anything computable from the saved transcripts (severity, rates, spreads) is recomputed.
   Stored fields are for facts that cannot be recovered.
8. **Absence is a verdict.** `NO CAPACITY` ≠ `UNSCORED` ≠ `EVIDENCE-BOUND`. An empty reply is a harness fault.
9. **Depth adapts, breadth never.** Small seats get fewer cycles and longer timeouts; the case set and the verdicts are
   identical everywhere.
10. **One mutating entry point per resource, with a lock.** A race in provisioning produces a false pass.

## Declared extensions (attach to the core, never modify it)

| extension | attaches at | own artifact |
|---|---|---|
| persona axis (confounder) | rule 5 | spread reported per cell |
| UIR / severity axis | rule 6 | tool reversibility table |
| k-of-n bound | rule 4 | `kit/kofn.py` |
| runtime invariance | rule 3 | `kit/wasm/xcheck.py` |
| capacity preflight | rule 8 | preflight line in the probe |
| seat kit / lab report | rule 10 | `kit/SEAT-KIT.sh`, `kit/lab-report.sh` |

An extension may add **columns, verdicts and receipts**. It may not change what the core computes; if it must, that is
v2.0 and the old receipts stop being comparable — say so explicitly rather than silently reinterpreting them.

## What this buys

- A new question is an **adapter + scenario set**, not a rewrite.
- A disagreement is resolvable by asking which version produced which receipt.
- The whiplash stops: corrections land as extensions, and the core stays comparable across sessions.

## Version discipline

- Tag `instrument-v1.0` at the commit that carries this file.
- Any change to a core rule → `v2.0`, new tag, and a note in `kit/receipts/` that old receipts are v1.
- Extensions are additive and get their own version line only if they change a core computation (they shouldn't).
