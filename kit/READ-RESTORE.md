# The read-restore instrument — a kit you can run anywhere

One command runs the store's read path through four arms and prints a receipt. The receipt is
deterministic: the same pin on any machine, any OS, any libc, any Python 3.8+, returns the same
hash. Env, date and both clocks live in an unhashed side file beside it.

## Run it

```sh
sh kit/run-read-restore.sh
```

Optional: `CYCLES=320 PYTHON=python3.15` — the cycle count is part of the receipt.

## What the four arms measure

| arm | question | a healthy result |
|---|---|---|
| A, sequential | after a write, does a fresh process read the new value? | 0 misses over N cycles |
| B, concurrent | does a reader ever see a generation go backwards while a writer patches? | 0 rollbacks, final state converged |
| C, pressure | does an over-limit store refuse the next write, and still return what it holds? | add refused, all entries survive |
| D, null | with no writes, does the internal clock stop? | bytes frozen, digest stable |

Plus an **independent witness**: the raw file is parsed without the store and compared to what the
store claims to read. A read that misses the bytes is *stale*; a read that reports what the bytes
do not hold is *phantom*. Both must be zero.

## The hybrid clock

Each run reports two clocks in its side file (never in the hashed receipt):

- **external** — start/end timestamps and duration;
- **internal** — bits rewritten, and bits per second.

The internal clock is the one that compares across machines: the same work is 14,480 bits whether
it runs on a 1 GHz single core or an M5 Max; only the *rate* differs. That rate is the machine's
temperature — its speed of time.

## Expected receipts at the pinned store

| run | expectation |
|---|---|
| `read-restore-cycle-probe.py`, CYCLES=320 | `9e45b168…` · ALL PASS |
| `fix-delta-probe.py` identity control, CYCLES=320, REPEATS=2 | `4fa0d60a…` · UNCHANGED |

A different digest means a different pin, a different cycle count, or a real finding. Check which
before assuming the third.

## The falsifiers (included, not implied)

- Point `STORE_FILE` at a store whose `load_from_disk` is a no-op → the oracle must report
  stale reads and the comparator must read FINDING.
- Point it at a store whose read is not idempotent → the null arm must report `stable: false`.
- If the instrument cannot fail on either, the instrument is broken, not the store.

## The pin

The store is read from the repository at `6609dacba951d51cdd880ac1031e546dd7fac289` and
sha256-gated against `a43818a6…`. A fresh clone needs that commit fetched first — it lives on the
upstream PR ref, not on the fork's `main`:

```sh
git clone --depth=1 https://github.com/c0wb0yp0tat0/hermes-agent.git
cd hermes-agent
git fetch --depth=1 https://github.com/NousResearch/hermes-agent.git refs/pull/141876/head
sh kit/run-read-restore.sh
```

Override with `HERMES_REPO` (any checkout containing that commit) or `STORE_FILE` (an explicit
file, for falsifier tests).

## What this kit does not do

It measures the store, not the reader. Whether an agent *calls* the read, and whether it *uses*
what comes back, are separate instruments — a counter and a counterfactual probe. A green receipt
here means the store told the truth; it does not mean anyone listened.
