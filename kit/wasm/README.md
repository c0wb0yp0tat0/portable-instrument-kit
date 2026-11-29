# The WASI probe module

`hello.wasm` is a 115 KB WASI module built from `hello.c` with wasi-sdk 34:

```
clang --sysroot=$WASI_SDK/share/wasi-sysroot -o hello.wasm hello.c
```

It exists so every seat can answer one question with one command: **does a WASI runtime execute here?**
`wasmedge hello.wasm` printing `wasi-ok` is the positive control; a missing runtime, an unsupported
architecture, or a broken sysroot each produce a different failure, and each failure is a finding.

WasmEdge publishes builds for x86_64 and aarch64 (manylinux, macOS, no Windows bundle at 0.18.1) — so
riscv64 (uConsole) and armv7 (PocketCHIP) are unsupported-architecture findings, not test failures.
