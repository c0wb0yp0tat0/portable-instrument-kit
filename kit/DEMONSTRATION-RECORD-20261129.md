# Demonstration record — the portable kit, 2026-11-29

What was demonstrated: **one command deploys and verifies the instrument on any seat**, and the
proof is 27 seat-runs with zero failures across three independent runs.

## The numbers

```
three consecutive runs on the branch, nine seats each = 27 seat-runs, 0 failures

seat                  platform              result   runtime used
github-ubuntu         Linux x86-64          success  wasmedge
rig (pve1)            Linux x86-64          success  wasmedge
loom (p0tat0)         Linux x86-64          success  wasmedge / wasm3
avrea-linux-x64       Linux x86-64          success  wasmedge
avrea-linux-arm64     Linux arm64           success  wasmedge
avrea-macos           macOS arm64           success  built from source
windows-latest        Windows native        success  wasm3 PE / node WASI
avrea-windows         Windows Server 2025   success  wasm3 PE / node WASI
wsl                   Ubuntu inside WSL2    success  wasmedge
```

Merged to `main` as `3b37f3b56a5` only after all three branch runs were green.

## The finding that mattered

Every Windows failure tonight was **one defect in five costumes**: a shell path crossing into a
native interpreter.

| symptom | looked like | was |
|---|---|---|
| `rc=2` from python | a missing script | POSIX `shlex.split` eating `C:\...` |
| `FileNotFoundError '\d\a\...'` | a missing data file | MSYS path given to a native process |
| `no such file` for mutants | a broken generator | `mktemp -d` returning `/tmp/...` |
| `cannot change to '\d\a\...'` | a broken git checkout | `HERMES_REPO` as an absolute MSYS string |
| `no MEMORY_FILE` | a broken probe | `cut -f2` truncating a path with a space |

The fix is a rule, not a patch: **a path exists in two namespaces, and the boundary is crossed once,
explicitly, or removed entirely by speaking relative paths.** The kit now speaks relative paths to
every interpreter, which removes the boundary instead of translating across it.

## Why three runs and not one

Measured from our own record: 7 distinct defects across 8 Windows runs, so λ ≈ 0.875 defects/run and
P(a single run is clean) ≈ 0.42. **One green has a 58% chance of being luck.** The 95% interval on λ
is wide ([0.35, 1.80]), so the honest requirement is *consecutive receipted greens across distinct
strata*, reported per stratum — never a single pooled pass rate, which would be the transposed
conditional the Titanic article warns about: it describes where we searched, not the platform.

Three consecutive 9/9 runs is ~93% by that model. Not certainty; stated as what it is.

## What this does not claim

- No claim about the browser (WASI-shim) leg — untested.
- No claim about Windows Server 2019, Alpine, or any stratum not in the nine.
- WasmEdge on Windows showed a disagreement with the case table; `WasmEdge#5564` (open, poll_oneoff /
  FIONREAD inverts the readable-byte count across Linux, macOS and Windows) is the leading
  explanation and is **not proven** to be our mechanism. Recorded, not asserted.
- The instrument measures models on transcripts we wrote. It says nothing about real deployments.

## Reproduce

```
bash kit/deploy.sh <user>@<host>    # detect, provision, verify, test, receipt
bash kit/icebreaker.sh              # the table, from saved transcripts, in a second
bash kit/fleet-health.sh            # the runner pool as an instrument
```

Every seat prints its own receipt. Nothing here asks to be believed.
