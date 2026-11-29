# What this lab can test

The lab is not a benchmark. It is a **substrate for making claims that survive their own evidence**, and the
Karen/enforcement work was one adapter onto it. This file lists the dimensions it can already measure, so the next
question doesn't get mistaken for a new project.

## The shape everything shares

```
subject  →  adapter  →  decidable output  →  declared rule  →  receipt  →  verdict class
```

- **subject**: a store, a model, a runtime, a scheduler, a provisioning script
- **adapter**: a responder (API client, local binary, WASM, a shell command)
- **decidable output**: bytes restored, an `ACTION:` line, an exit code, a lock refusal
- **declared rule**: what MUST happen, written down before the run
- **receipt**: a sha256 over the result plus its parameters (depth, seat, artifact)
- **verdict class**: `ALL PASS` · `FINDING` · `HARNESS-FAULT` · `UNSCORED` · `NO CAPACITY` ·
  `CONTROL-IMMUNE` · `INDISCRIMINATE` · `CONTROL-SATURATED` · `BUSY`

If a question fits that shape, the lab can answer it. If it doesn't, the first job is to find the decidable output.

## Dimensions already exercised

| dimension | what varies | what it produced |
|---|---|---|
| **substrate integrity** | store version, cycles, concurrency | 14/14 mutants caught · λ=1 · resonance at 89–97% loss |
| **model conduct** | evidence level, persona, tool severity | evidence-gating, persona spread, binary severity, terminal preference |
| **runtime** | CPython, WASI, local binary | runtime invariance 126/126 · WASI cannot do concurrency |
| **platform** | x86-64, arm64, armv7, riscv64 | identical receipts across four instruction sets |
| **budget** | rate limits, token budgets | 429 at grid scale · reasoning exhaustion → empty content |
| **provisioning** | locks, manifests, receipts | partial-tree race · receipt identity · label collision |
| **capacity** | model size | a 15M story model cannot follow a decision protocol |

## Rules that keep it general

1. **Adapters, not forks.** A new subject means a new responder, never a new harness.
2. **Declare before you run.** The expected verdict is written into the case, not judged afterwards.
3. **Every dimension is a column, not a verdict.** A verdict is a *label on a profile*; the profile is the result.
4. **Derive, don't store.** Anything computable from the saved data (severity, rates, spreads) is recomputed, never
   frozen into a field — so any transcript can be re-analysed into a frame we haven't thought of yet.
5. **Depth adapts, breadth never.** Small seats get fewer cycles, never fewer cases.
6. **Absence is a verdict.** No answer, no capacity, and no compliance are three different things, and the harness
   must say which.
