#!/usr/bin/env node
/**
 * node-wasi-runner — run a WASI module where WasmEdge and wasm3 cannot go.
 *
 *   node node-wasi-runner.mjs <module.wasm> [args...]
 *
 * Node ships WASI in core (node:wasi), so any machine with Node can execute the instrument without
 * installing a runtime. That matters for two environments the native runtimes do not reach:
 *   - a host whose platform has no WasmEdge or wasm3 build,
 *   - CI images and dev machines that already have Node and nothing else.
 *
 * The same module bytes, the same stdin/stdout contract, the same decisions. A browser reaches the
 * same place through a WASI shim (browser_wasi_shim / jco); Node is the shim-free case.
 *
 * Exit code follows the module's own exit, so a harness can treat this exactly like a native runtime.
 */
import { readFile } from "node:fs/promises";
import { WASI } from "node:wasi";
import { argv, stderr, exit } from "node:process";

const [wasmPath, ...args] = argv.slice(2);
if (!wasmPath) {
  stderr.write("usage: node-wasi-runner.mjs <module.wasm> [args...]\n");
  exit(2);
}

let wasi;
try {
  wasi = new WASI({
    version: "preview1",
    args: [wasmPath, ...args],
    env: process.env,
    stdin: 0,
    stdout: 1,
    stderr: 2,
    returnOnExit: true,
  });
} catch (err) {
  // older Node exposes the same API without the version field
  wasi = new WASI({ args: [wasmPath, ...args], env: process.env, stdin: 0, stdout: 1, stderr: 2, returnOnExit: true });
}

const bytes = await readFile(wasmPath);
const module = await WebAssembly.compile(bytes);
const instance = await WebAssembly.instantiate(module, wasi.getImportObject());
const code = wasi.start(instance);
exit(typeof code === "number" ? code : 0);
