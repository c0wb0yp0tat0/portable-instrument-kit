# portable-instrument-kit

One command puts a measurement instrument on a machine you can reach — any OS, any architecture —
and the machine proves it worked with its own receipt.

```sh
bash kit/deploy.sh user@host
```

No flags. It reads the seat's kernel and architecture, provisions a runtime that seat can actually
execute (WasmEdge bundle → Node's built-in WASI → shipped wasm3 → source build), verifies the sha256
of module and runtime **on the seat**, runs the instrument, and prints a `SEAT_RECEIPT`.

A seat with no keys: `SSH_PASS=… bash kit/deploy.sh user@host`.

## Why it works where other kits don't

Almost every "portable" script breaks on Windows for one reason: **a path exists in two namespaces,
and nothing tells you when you cross.** Git Bash says `/d/…`, the native interpreter says `D:\…`, and
the failure arrives as something else entirely:

| what you see | what it is |
|---|---|
| `rc=2 can't open file` | POSIX `shlex.split` eating `C:\…` |
| `FileNotFoundError '\d\a\…'` | an MSYS path handed to a native process |
| `cannot change to '\d\a\…'` | an absolute MSYS path given to `git.exe` |
| a generated file "missing" | `mktemp -d` returning `/tmp/…` on Windows |
| `no MEMORY_FILE` | a path truncated at its first space |

This kit removes the crossing instead of translating across it: **every path handed to an interpreter
is relative to the repository root**, and the process runs from there. Where a boundary is
unavoidable, `kit/lib/portable.sh` is the single place that knows about it — along with the GNU
utilities macOS and Git Bash don't ship, and a lock that is optional where `flock` doesn't exist.

A seat that cannot obtain a runtime records a **GAP**; it does not turn red. A step that fails prints
its own output; nothing is captured and swallowed.

## What it needs

`bash`, `git`, `python3` (3.8+), and on Windows the Git Bash that comes with Git for Windows.
`node`, WasmEdge and a C compiler are optional and auto-detected.

## What a run looks like

```
seat=user@host os=Linux machine=riscv64 -> asset=wasm3-riscv64
sha OK on the seat
runtime in use: ./wasm3
Wasm3 v0.9.2 on rv64imafdc
table: 5 ok, 0 bad
SEAT_RECEIPT 873160d3…
```

For the store instrument, expected exactly:

```
RECEIPT_SHA256        9e45b168282a9b97…   ALL PASS
DELTA_RECEIPT_SHA256  4fa0d60ad81ef84e…   UNCHANGED
```

A different digest means a different pin, a different cycle count, or a real finding — check in that
order, because the third is the rarest and the most expensive to assume.

## Limits

- No file locking and no subprocess under WASI: a seat reached this way runs the classifier and the
  read path, never the concurrency arm.
- The browser WASI-shim leg is untested.
- The instrument measures models on transcripts written for the purpose. Nothing here is a claim
  about real deployments.

## Evidence

Nine seats, three consecutive runs, zero failures, and the numbers behind each one:
**[EVIDENCE.md](EVIDENCE.md)**.

MIT. Provenance: extracted from `c0wb0yp0tat0/hermes-agent` at `3b37f3b56a5`, where the full
experiment lives.
