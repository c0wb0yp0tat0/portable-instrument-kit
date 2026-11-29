# portable-instrument-kit

This puts a measurement instrument on a machine you can reach, and the machine proves it worked.

```sh
bash kit/deploy.sh user@host
```

There are no flags. The script asks the seat what it is, because the seat is the only thing that
knows. It reads the kernel and the architecture, then provisions a runtime that seat can actually
execute: WasmEdge if the vendor ships a bundle for it, Node's built-in WASI if Node is there, the
wasm3 build in this repo, or a compile from source. It copies the module and the kit, checks the
sha256 of both on the seat, runs the instrument, and prints a receipt.

If the seat has no keys, pass a password: `SSH_PASS=... bash kit/deploy.sh user@host`.

## The thing it gets right

Most kits that claim to be portable fall over on Windows, and they fall over for one reason. A path
lives in two namespaces. Git Bash writes `/d/...` and the native interpreter reads `D:\...`, and
nothing warns you when you cross. The error you get back describes something else:

| you see | what happened |
|---|---|
| `rc=2 can't open file` | the command line was split with POSIX rules and ate the backslashes |
| `FileNotFoundError '\d\a\...'` | a shell path was handed to a native process |
| `cannot change to '\d\a\...'` | the same, passed to git |
| a generated file that is "missing" | `mktemp -d` returned `/tmp/...`, which the native process read as `\tmp\...` |
| `no MEMORY_FILE` | the path was split at its first space and cut short |

This kit does not translate across that boundary. It removes it. Every path handed to an interpreter
is relative to the repository root, and everything runs from there, so both sides mean the same string
by it. Where a crossing cannot be avoided, `kit/lib/portable.sh` is the only file that knows about it.
That file also carries the shims for utilities macOS and Git Bash do not ship, and it makes the lock
optional where `flock` is absent rather than pretending to hold one.

Two rules follow from the same idea. A seat that cannot obtain a runtime records a gap and still
counts its other checks. A step that fails prints its own output, because a captured failure is how
five of the defects above survived several rounds of debugging.

## What you need

Bash, git and Python 3.8 or newer. On Windows, the Git Bash that comes with Git for Windows. Node, a
WasmEdge install and a C compiler are optional and detected if present.

## What a run looks like

```
seat=user@host os=Linux machine=riscv64 -> asset=wasm3-riscv64
sha OK on the seat
runtime in use: ./wasm3
Wasm3 v0.9.2 on rv64imafdc
table: 5 ok, 0 bad
SEAT_RECEIPT 873160d3...
```

The store instrument is deterministic, so it prints the same receipt on any machine that runs the
same pin for the same number of cycles. At the pinned commit and 320 cycles the expected values are:

```
RECEIPT_SHA256        9e45b168282a9b97...   ALL PASS
DELTA_RECEIPT_SHA256  4fa0d60ad81ef84e...   UNCHANGED
```

When a digest differs, it is one of three things. A different pin, a different cycle count, or a real
finding. Check in that order, because the third is the rarest and the most expensive to assume.

## What this does not claim

WASI gives no file locking and no subprocess, so a seat reached this way runs the classifier and the
read path and never the concurrency arm. The browser WASI shim is untested. The instrument measures
models on transcripts written for the purpose, and none of that is a claim about a real deployment.

## Evidence

Nine machines, three consecutive runs, zero failures, with the numbers behind each one:
[EVIDENCE.md](EVIDENCE.md).

MIT. Extracted from `c0wb0yp0tat0/hermes-agent` at `3b37f3b56a5`, where the full experiment lives.
