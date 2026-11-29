# Evidence

One deployment, measured end to end. None of this is a requirement for using the kit; it is what
happened when it was pointed at nine machines we own.

## Nine seats, three consecutive runs

| seat | platform | runtime the seat provisioned for itself |
|---|---|---|
| github-ubuntu | Linux x86-64 | wasmedge |
| rig | Linux x86-64 | wasmedge |
| loom | Linux x86-64 | wasm3 |
| avrea-linux-x64 | Linux x86-64 | wasmedge |
| avrea-linux-arm64 | Linux arm64 | wasmedge |
| avrea-macos | macOS arm64 | built from source on the seat |
| windows-latest | Windows native | wasm3 PE / node WASI |
| avrea-windows | Windows Server 2025 | wasm3 PE / node WASI |
| wsl | Ubuntu inside WSL2 | wasmedge |

**27 seat-runs, zero failures.** Runs `46254741793`, `46254791765`, `46254797965` — 9/9 each, merged
only after all three were green.

## Everything below was measured, not estimated. Receipts are sha256 prefixes.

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

## From the project's own record: 7 distinct defects across 8 Windows runs, so the discovery rate is

From the project's own record: 7 distinct defects across 8 Windows runs, so the discovery rate is
λ ≈ 0.875 per run and P(a single run is clean) ≈ 0.42. **One green has a 58% chance of being luck.**

The 95% interval on that rate is wide ([0.35, 1.80]), so no precise number of runs can be justified
by it. What can be said is the shape: consecutive receipted greens across *distinct strata*, reported
per stratum — never a single pooled pass rate, which is the transposed conditional that conditional
probability exists to expose: `P(lived | woman)` and `P(woman | lived)` are not the same number, and
`P(green)` without `P(green | platform)` describes where you searched, not the machine.

## The acceptance rule in this repo is not home-grown; it is applied conditional probability, and the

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
