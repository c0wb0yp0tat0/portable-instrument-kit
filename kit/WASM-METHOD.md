# The WASM method is mistake-proofing, not portability

Portability is a side effect. The reason to dispatch this way is that it removes the places where
we made mistakes today.

## The failures this method eliminates by construction

Every one of these happened in a single session, and every one was procedural:

| what happened | why it was possible | under this method |
|---|---|---|
| a "portable" binary built with `-march=native` ran on the builder and faulted elsewhere (loom) | the artifact encoded a CPU | the module has no CPU in it |
| a NEON binary took SIGILL on the A8, docs notwithstanding | a flag chosen from a datasheet | no flags are chosen |
| llama.cpp faulted on the C906 with RVV/half-float enabled | the builder's ISA leaked into the artifact | the interpreter is built once per arch and tested by running it |
| a 34 MB model truncated mid-download was read as complete (`dim = 1`) | nothing checked length before use | sha verified on the seat before execution |
| two seats ran two different probe versions and reported contradictory verdicts | provenance recorded is not provenance enforced | module hash is printed by the seat itself |
| the uConsole had no `cmake`, so the toolchain path dead-ended | each seat needed its own build | a seat needs `uname -m` and a writable home |

The common shape: **a decision that could be got wrong**. This method deletes the decisions.

## What it does not fix

Stated so it is never mistaken for a guarantee:

- **Subject parameters.** A reasoning model given an instruct model's token budget returns empty
  content. That is a real mistake the method does not touch — hence `subject-profiles.json`.
- **Measurement design.** Bad scenarios, bad labels, a transposed conditional — all still possible.
  The instrument has controls for these; the transport has no opinion.
- **The ceiling.** No file locking, no subprocess under WASI. A seat reached this way can run the
  read path and the classifier, not the concurrency arm. The instrument says so rather than
  scoring a narrower experiment silently.

## The rule

> If a step can be done two ways and one of them is wrong on some seats, remove the step.
> If a value can be produced by two parties, make the seat produce it and the dispatcher check it.

That is why the seat declares its own architecture, why the seat verifies the hash, and why the
seat prints the receipt. The dispatcher never asserts what it cannot see.
