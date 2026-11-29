# portable-instrument-kit

**What this is.** A kit that puts a measurement instrument on a machine you can reach, and makes the
machine prove it worked. One command, no flags, no assumptions about the platform.

**The one command.**

```sh
bash kit/deploy.sh user@host
```

**What it does, in order.**

1. Asks the seat for its kernel and architecture. The seat answers; the dispatcher does not guess.
2. Provisions a runtime the seat can execute: WasmEdge bundle, Node's built-in WASI, the wasm3 build
   in this repo, or a compile from source.
3. Copies the module and the kit.
4. Verifies the sha256 of both on the seat, not locally.
5. Runs the instrument and the battery.
6. Prints a `SEAT_RECEIPT`.

A seat with no keys takes a password: `SSH_PASS=... bash kit/deploy.sh user@host`.

## Why it works where other kits do not

**The defect.** A path lives in two namespaces on Windows. Git Bash writes `/d/...`, the native
interpreter reads `D:\...`, and nothing warns you when you cross. The error describes something else.

| You see | What happened |
|---|---|
| `rc=2 can't open file` | command line split with POSIX rules; the backslashes were eaten |
| `FileNotFoundError '\d\a\...'` | a shell path handed to a native process |
| `cannot change to '\d\a\...'` | the same path handed to git |
| a generated file that is "missing" | `mktemp -d` returned `/tmp/...`, read as `\tmp\...` |
| `no MEMORY_FILE` | the path was split at its first space |

**The fix.** This kit removes the boundary instead of translating across it. Every path handed to an
interpreter is relative to the repository root, and everything runs from there, so both sides mean the
same string. Where a crossing cannot be avoided, `kit/lib/portable.sh` is the single file that knows
about it. That file also carries shims for utilities macOS and Git Bash do not ship, and it makes the
lock optional where `flock` is absent instead of pretending to hold one.

**Two rules follow.** A seat that cannot obtain a runtime records a gap and still counts its other
checks. A step that fails prints its own output, because a captured failure is how five of the defects
above survived several rounds.

## What you need

Bash, git, and Python 3.8 or newer. On Windows, the Git Bash that ships with Git for Windows. Node, a
WasmEdge install, and a C compiler are optional and get detected if present.

## What a run prints

```
seat=user@host os=Linux machine=riscv64 -> asset=wasm3-riscv64
sha OK on the seat
runtime in use: ./wasm3
Wasm3 v0.9.2 on rv64imafdc
table: 5 ok, 0 bad
SEAT_RECEIPT 873160d3...
```

The store instrument is deterministic. The same pin at the same cycle count prints the same receipt on
any machine. At the pinned commit and 320 cycles:

```
RECEIPT_SHA256        9e45b168282a9b97...   ALL PASS
DELTA_RECEIPT_SHA256  4fa0d60ad81ef84e...   UNCHANGED
```

When a digest differs, it is one of three things: a different pin, a different cycle count, or a real
finding. Check them in that order. The third is the rarest and the most expensive to assume.

## What this does not claim

- No file locking and no subprocess under WASI. A seat reached this way runs the classifier and the
  read path, never the concurrency arm.
- The browser WASI shim is untested.
- The instrument measures models on transcripts written for the purpose. None of this is a claim about
  a real deployment.

## Evidence

Nine machines, three consecutive runs, zero failures, with the numbers behind each one:
[EVIDENCE.md](EVIDENCE.md).

MIT. Extracted from `c0wb0yp0tat0/hermes-agent` at `3b37f3b56a5`, where the full experiment lives.
