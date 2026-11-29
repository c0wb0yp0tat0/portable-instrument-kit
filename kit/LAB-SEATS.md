# LAB SEATS — what each machine is, and which instrument attaches to it

One row per seat. The point of this file is that *no instrument claims a seat it hasn't measured*: every row
names the transport, the depth class, and the receipt that proves the last run.

## Seats

| seat | arch | cores | RAM | storage | kernel | toolchain | python | SIMD reality | depth class |
|---|---|---|---|---|---|---|---|---|---|
| **pve1** (this host) | x86-64 | 12 | 32 GB | 70 GB | 7.0.14 | gcc 13 | 3.13.5 | AVX-512 class | standard |
| **p0tat0** (loom) | x86-64 | — | — | — | — | — | 3.15.2 via uv | standard | standard |
| **c0wb0y** | Windows (Win241) | — | — | — | — | no pwsh 7, no git.exe | 3.15.2 via uv | — | standard |
| **github-ubuntu** | x86-64 | 4 | 16 GB | ephemeral | — | — | 3.15.2 via uv | full | standard |
| **avrea-linux-x64** | x86-64 | 2 | 8 GB | ephemeral | — | — | 3.15.2 via uv | full | standard |
| **avrea-linux-arm64** | arm64 | 2 | 8 GB | ephemeral | — | — | 3.15.2 via uv | NEON | standard |
| **avrea-macos** | arm64 | 8 | 16 GB | ephemeral | — | — | 3.15.2 via uv | NEON | standard |
| **avrea-windows** | x64 | 2 | 8 GB | ephemeral | — | — | 3.15.2 via uv | full | standard |
| **uConsole R-01** `.202` | **riscv64** (`rv64imafdcvu`) | 1 | 961 MB | 29.7 G eMMC | 5.4.61 | gcc 11 | 3.10.12 | **draft RVV 0.7.1** (T-Head C906) — standard RVV code SIGILLs; force scalar | small |
| **PocketCHIP** `.243` | **armv7l** (rev 2) | 1 | 492 MB | 6.6 G UBI/NAND | 4.4.13 (2016) | gcc 8 (gnueabihf) | 3.7.3 system · 3.15.2 prebuilt | **real NEON** (`neon vfpv3 vfpd32`) | small |

## Which instrument attaches, and how

| instrument | transport to the seat | what it proves |
|---|---|---|
| **seat-kit** (`kit/SEAT-KIT.sh`) | `kit/seat-sync.sh user@host <python>` | the seat's kit is complete (manifest), the instrument runs, the battery catches every mutant, both probes declare their verdicts |
| **read-restore instrument** | inside seat-kit | the pinned store survives a cycle at declared depth |
| **attack battery** (14 cases) | inside seat-kit | every mutant is caught — including on a git-less tree |
| **evidence probes** (escalation, enforcement) | inside seat-kit (stubs) · `KAREN_RESPONDER=…` for a real subject | the two frames score as declared |
| **WASI scorer** (`kit/wasm/scorer.wasm`) | WasmEdge on any seat | the classification logic runs in a sandbox |
| **local-model adapter** (`responder-llamac.py`) | seat-local binary + model | a subject that never leaves the device |

## Three transports, one measurement

The amplifier is that the *same* decision logic now travels by three routes, and each route reaches a set of
machines the others cannot:

| transport | reaches | cannot reach | what it proves |
|---|---|---|---|
| **CPython probes** (3.10–3.15) | any seat with a Python and a directory — x86-64, arm64, armv7, riscv64 | sandboxes, no-root targets, WASI | the full instrument: read-restore, concurrency, mutants |
| **WASM scorer** (`kit/wasm/scorer.wasm`, 90 KB) | anything with a WasmEdge runtime — verified on x86-64 and arm64 in CI | WASI has no file locking and no subprocess, so only the read path, never the concurrency arm | the classification logic is portable **past the interpreter** |
| **Local binary** (`llama2.c` + a 60 MB model) | a seat with a C compiler and 500 MB — verified on both handhelds | anything needing more RAM than the seat has | a subject that never leaves the device; `NO CAPACITY` becomes measurable |

**Why this is amplification rather than redundancy:** each transport multiplies the number of seats that can host a
measurement without changing what is measured. The scorer is the seed of that — 90 KB, no dependencies, no root, no
Python — and it is the only route that survives on a target with no package manager at all.

## Rules the seat table encodes

1. **Depth adapts, breadth never.** A small seat runs fewer cycles, the *same* cases and verdicts.
2. **One provisioning path.** `seat-sync.sh` — hash verified on the seat *before* unpacking, lock held throughout.
3. **A seat is kitted when it says so with a receipt**, not when a file exists: `kit_sha256` + `SEAT_RECEIPT`.
4. **No instrument claims a seat it hasn't measured.** A queued job is `pending`, not `green`.
5. **Vector units are not to be trusted by name.** `rv64imafdcvu` is draft RVV; a standard vectorized build will
   fault. On a seat like that, scalar-forced + `--no-mmap --no-warmup` + repacking disabled is the entry price.

## Last receipts

| seat | kit_sha256 | seat receipt | instrument | battery |
|---|---|---|---|---|
| pve1 | `3c2be3a9…` | `d22f5810…` | `bf3077ba…` ALL PASS | 14/14 |
| PocketCHIP | `10a4a1ad…` | `c9e72012…` | `3a417f50…` ALL PASS (40c) | 14/14 |
| uConsole | pending re-sync | — | `bf3077ba…` ALL PASS | pending |
| git-less tree | — | — | `bf3077ba…` (60c) | 14/14 |
