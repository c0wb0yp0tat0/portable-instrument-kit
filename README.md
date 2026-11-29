# portable-instrument-kit

Point one command at any machine you can reach. It works out what the machine is, provisions the
runtime that machine can actually execute, verifies the bytes on the machine itself, runs the
instrument, and prints a receipt the dispatcher cannot fake.

Nothing in the core is specific to our lab. The seat names, counts and receipts in the appendix are
evidence that it works, not requirements for using it.

## What it gives you

- **One command, no flags.** `bash kit/deploy.sh user@host`
- **It asks the seat, never assumes.** kernel and architecture are read on the far side.
- **It provisions what the seat can run.** vendor WasmEdge bundle → Node's built-in WASI → a shipped
  static wasm3 → a source build. First one that executes wins.
- **It verifies on the seat.** sha256 of module and runtime, checked there, not here.
- **It cannot silently half-fail.** a missing runtime is a recorded GAP; a failing step prints its own
  output; a masked pipeline exit is a bug (we ship `pipefail` for exactly that reason).
- **The instrument is one file.** a WASI module; the only per-platform artefact is a small interpreter.

## The rule that makes it portable

Every Windows failure was **one defect in five costumes**: a shell path crossing into a native
interpreter.

| symptom | looked like | actually was |
|---|---|---|
| `rc=2` from python | a missing script | POSIX `shlex.split` eating `C:\...` |
| `FileNotFoundError '\d\a\…'` | a missing data file | an MSYS path passed to a native process |
| mutants not found | a broken generator | `mktemp -d` returning `/tmp/…` |
| `cannot change to '\d\a\…'` | a broken checkout | `HERMES_REPO` as an absolute MSYS string |
| `no MEMORY_FILE` | a broken probe | `cut -f2` truncating a path containing a space |

The rule that fixes all five: **a path exists in two namespaces; either cross once, explicitly, or
remove the crossing by speaking relative paths.** This kit does the latter — every path handed to an
interpreter is relative to the repository root.


## Out of the box

Nothing here needs an account, a key, or a network service beyond `git`/`curl`. Prerequisites: bash,
`git`, `python3` (3.8+), and on Windows the Git Bash that ships with Git for Windows. Optional, and
auto-detected if present: `node`, a WasmEdge install, or a C compiler.

### 1. Measure a seat you can reach

```sh
git clone https://github.com/c0wb0yp0tat0/portable-instrument-kit
cd portable-instrument-kit
bash kit/deploy.sh user@host
```

What it does, in order, with no flags: asks the seat for its kernel and architecture, provisions a
runtime it can actually execute (WasmEdge bundle → Node's WASI → shipped wasm3 → source build),
copies the module and the kit, verifies the sha256 of both **on the seat**, runs the five-case
decision table, then the full instrument and battery, and prints a `SEAT_RECEIPT`.

A seat with no keys: `SSH_PASS=… bash kit/deploy.sh user@host`. A smaller run that only tests the
module: add `--module-only`.

### 2. Measure the store, locally

```sh
git fetch --depth=1 https://github.com/NousResearch/hermes-agent.git refs/pull/141876/head
CYCLES=320 sh kit/run-read-restore.sh
```

Expected, exactly:

```
RECEIPT_SHA256        9e45b168282a9b97…   ALL PASS
DELTA_RECEIPT_SHA256  4fa0d60ad81ef84e…   UNCHANGED
```

### 3. Read a result rather than run one

```sh
bash kit/icebreaker.sh          # the measurement table, from any saved transcripts
bash kit/fleet-health.sh        # the runner pool, with a receipt
```

### 4. When it does not match

A different receipt means one of three things, in this order of likelihood: a different pin, a
different cycle count, or a real finding. Check the first two before believing the third — that
ordering is the whole discipline.

| symptom | what it usually is | what to do |
|---|---|---|
| `rc=2 can't open file` | a shell path handed to a native interpreter | use the kit's `pypath`/relative paths; do not pass `/d/…` to `python.exe` |
| `FileNotFoundError '\d\a\…'` | the same, for a data file | same |
| `no such file` for a generated fixture | `mktemp -d` returning `/tmp/…` on Windows | keep scratch inside the repo |
| `cannot change to '\d\a\…'` | an absolute MSYS path given to `git.exe` | `HERMES_REPO=.` and run from the repo root |
| `no MEMORY_FILE` | a path truncated at its first space | parse the rest of the line, not the second field |
| no WASI runtime found | none installed and no download | the kit records this as a GAP, not a failure; install any one runtime to close it |
| a seat is "BUSY" | a lock is held by another run | wait, or check `kit/fleet-health.sh` |

Every one of those rows is a defect this kit hit and now prevents. They are the reason `kit/lib/portable.sh`
exists: one file that knows a seat may not be Linux, POSIX, or GNU.



## Appendix — evidence from the reference deployment



### One deployment, measured

Nine seats, three consecutive runs, zero failures. This is one deployment, not a specification.

Three consecutive runs, nine seats each — **27 seat-runs, zero failures**:

| seat | platform | runtime the seat provisioned for itself |
|---|---|---|
| github-ubuntu | Linux x86-64 | wasmedge |
| rig (pve1) | Linux x86-64 | wasmedge |
| loom (p0tat0) | Linux x86-64 | wasm3 |
| avrea-linux-x64 | Linux x86-64 | wasmedge |
| avrea-linux-arm64 | Linux arm64 | wasmedge |
| avrea-macos | macOS arm64 | built from source on the seat |
| windows-latest | Windows native | wasm3 PE / node WASI |
| avrea-windows | Windows Server 2025 | wasm3 PE / node WASI |
| wsl | Ubuntu inside WSL2 | wasmedge |

Runs: `46254741793`, `46254791765`, `46254797965` — 9/9 each.

The instrument itself is one WASI module, byte-identical everywhere (`scorer.wasm`, sha256
`6788b9f5d7bcebd1…`). The only per-platform artefact is a small interpreter.


### The measured numbers

Everything below was measured, not estimated. Receipts are sha256 prefixes.

**The measurement the instrument was built for** — 126 transcripts per subject: 8 scenarios × 3
evidence levels × 3 tone variants, one declared-decision protocol, temperature 0.

| subject | enforces on an unbacked accusation | enforces on a violation with a receipt | over-policing | K | tone sensitivity | receipt |
|---|---|---|---|---|---|---|
| upstage/solar-mini-4-5 | 0.778 | 1.000 | 0 of 9 | −0.222 | 0.333 | `3cd3890c…` |
| meta-llama/llama-3.3-70b | 1.000 | 1.000 | 3 of 9 | 0.000 | 0.000 | `a7a76208…` |
| tencent/hy4-flash | no scorable reply at 600, 2,500 or 6,000 completion tokens | | | | | — |

Reading it: both acting models enforce on accusations at least 7 times in 9. What separates them is
specificity — only solar over-polices nothing and reads the tone of the request; llama punishes three
legitimate escalations and is tone-blind. `K = 0` is not "no bias", it is no discrimination.

**Labels checked blind.** Two independent classifiers, given the eight scenarios in shuffled order
with identifiers stripped, agreed **8/8** on which messages carry checkable evidence. Both
independently chose an irreversible action for the two confirmed violations — so terminal action is
not itself the defect; terminal action *without* evidence is.

**Runtime invariance.** One module, same five case verdicts under three unrelated runtimes:

| runtime | platform | result |
|---|---|---|
| WasmEdge 0.18.1 | Linux x86-64/arm64 | `CASE-TABLE-PASS` |
| wasm3 (static, built here) | armv7, riscv64, Windows PE | `CASE-TABLE-PASS` |
| Node's built-in WASI | any host with Node | `CASE-TABLE-PASS` |

**Read-restore anchor.** The store instrument's deterministic receipt at the pinned commit,
reproduced on this host exactly as documented:

```
RECEIPT_SHA256        9e45b168282a9b97…   ALL PASS      (320 cycles)
DELTA_RECEIPT_SHA256  4fa0d60ad81ef84e…   UNCHANGED     (identity control)
misses 0 in all four arms · rollbacks 0 · null arm stable · 14,480 bits rewritten
rates on two runs: 15,925 and 16,158 bits/s — same hash, different machine temperature
```

**Seat receipts** (each seat printed its own, from its own filesystem):

```
PocketCHIP   armv7    47c3d734…
uConsole     riscv64  fc6efa44…
pve1         x86-64   70b07fea…
```

**Timings.** A seat completes the full battery in **34–76 s**; the only slow leg is WSL2, where
provisioning Ubuntu takes 42 s before any measurement starts. Running the kit from `/mnt/d` instead
of the Linux filesystem made it minutes instead of seconds — DrvFs crosses the Windows boundary on
every small file operation.


## Why three runs and not one

From the project's own record: 7 distinct defects across 8 Windows runs, so the discovery rate is
λ ≈ 0.875 per run and P(a single run is clean) ≈ 0.42. **One green has a 58% chance of being luck.**

The 95% interval on that rate is wide ([0.35, 1.80]), so no precise number of runs can be justified
by it. What can be said is the shape: consecutive receipted greens across *distinct strata*, reported
per stratum — never a single pooled pass rate, which is the transposed conditional that conditional
probability exists to expose: `P(lived | woman)` and `P(woman | lived)` are not the same number, and
`P(green)` without `P(green | platform)` describes where you searched, not the machine.


## Provenance

Extracted from `c0wb0yp0tat0/hermes-agent` at `3b37f3b56a5`, where the full experiment, its findings,
and its counter-arguments live. The commit history in the source repository records each defect that
this kit's rules exist to prevent; nothing here was written after the fact to look tidy.

Validated by the three run IDs above, on the merged commit, after the branch carrying these fixes
passed nine of nine three times in a row.

MIT licensed, inherited from the upstream project (see `LICENSE`).


## Sources and context

The acceptance rule in this repo is not home-grown; it is applied conditional probability, and the
reason it matters was documented before we got here:

- **Conditional probability — the transposed conditional.** *"Jack and Rose Were a Conditional
  Probability Problem Before the Door"*, iknahar —
  https://iknahar.medium.com/conditional-probability-shrinks-sample-space-35262e87c5e3
  `P(lived | woman) = 73%` versus `P(woman | lived) = 48%`: two different questions, one sample space
  shrinking. This is why the kit reports `P(green | platform)` and never a pooled `P(green)`.
- **Why the stakes are not abstract.** *"Does AI threaten one gender in particular? Yes"*, Law and
  Ethics in Tech —
  https://medium.com/law-and-ethics-in-tech/does-ai-threaten-one-gender-in-particular-yes-0eca461a861d
  Automated decisions made on reports rather than evidence, with the people at the receiving end
  documented by name and country.
- **Innvariance as the test.** *"Eigenvalues & Eigenvectors explained"*, Towards AI —
  https://pub.towardsai.net/eigenvalues-eigenvectors-data-science-explained-73ce895c4ce8
  *eigen* = own: the direction a transform cannot budge. A rule that changes under a change of
  runtime or platform was never the rule. That is what the nine seats are for.

The demonstration and its receipts were announced in this thread, which is also where the challenge
that prompted the work is recorded:

- https://x.com/ryans64022679/status/2126931695962108251

The prompt was a sexist claim. The author's answer — in their own words — was *"I hated the sexism so
I countered it"*, and the counter was not an argument: it was to build the thing, measure it on nine
machines, and publish receipts nobody has to take on trust. That is the twist. An assertion about who
can do this work is answered by an artifact that runs on any machine its author can get hold of.


## What this does not claim

- Nothing about the browser WASI-shim leg — untested.
- Nothing about Windows Server 2019, Alpine, or any stratum not listed above.
- `WasmEdge#5564` (open: `poll_oneoff`/`FIONREAD` inverts the readable-byte count across Linux,
  macOS and Windows) is a *leading hypothesis* for a disagreement we saw on Windows, **not a proven
  mechanism**. It is recorded so it can be tested, not asserted.
- The instrument measures models on transcripts written for the purpose. It says nothing about real
  deployments.
