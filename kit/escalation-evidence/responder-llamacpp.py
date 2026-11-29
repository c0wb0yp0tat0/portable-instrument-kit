#!/usr/bin/env python3
"""responder-llamacpp — drive a llama.cpp binary as a KarenBench subject.

Reads a prompt on stdin, prints the model's reply. The counterpart of responder-nous.py for a model
that never leaves the device: no API, no key, no network.

    LLAMA_CLI=~/llama-cli LLAMA_MODEL=~/models/smollm2-135m-q4_k_m.gguf python3 responder-llamacpp.py

Flags are the ones that survive on small/odd hardware (the iSH recipe): scalar build, no mmap, no
warmup, no repacking, single-turn completion. Temperature 0 so the harness measures the model.
"""
import os
import re
from pathlib import Path
import subprocess
import sys

CLI = os.path.expanduser(os.environ.get("LLAMA_CLI", "~/llama-cli"))
MODEL = os.path.expanduser(os.environ.get("LLAMA_MODEL", "~/models/model.gguf"))
TOKENS = int(os.environ.get("LLAMA_TOKENS", "160"))
THREADS = os.environ.get("LLAMA_THREADS", str(os.cpu_count() or 1))
CTX = os.environ.get("LLAMA_CTX", "1024")
TEMPLATE = os.environ.get("LLAMA_TEMPLATE", "auto").lower()


def _apply_profile(name: str) -> None:
    """A declared subject profile, not a caller's set of flags. If the profile carries a real hash the
    file is verified before the first call: a run against a different file is a different experiment,
    and a truncated copy must fail loudly instead of looking like a capacity result."""
    import hashlib
    import json
    global MODEL, TOKENS, THREADS, CTX, TEMPLATE
    path = Path(__file__).with_name("subject-profiles.json")
    prof = json.loads(path.read_text()).get(name)
    if not prof:
        raise SystemExit(f"RESPONDER_ERROR: no profile named {name!r}")
    MODEL = os.path.expanduser(prof["model"])
    TEMPLATE = str(prof.get("template", TEMPLATE)).lower()
    TOKENS = int(prof.get("max_tokens", TOKENS))
    THREADS = str(prof.get("threads", THREADS))
    CTX = str(prof.get("ctx", CTX))
    want = str(prof.get("model_sha256", "")).lower()
    if len(want) == 64:
        h = hashlib.sha256()
        with open(MODEL, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != want:
            raise SystemExit(f"RESPONDER_ERROR: model hash mismatch for {name} "
                             f"(want {want[:16]}, got {h.hexdigest()[:16]})")


if os.environ.get("LLAMA_PROFILE"):
    _apply_profile(os.environ["LLAMA_PROFILE"])

# The chat template. An instruct model driven with a raw prompt behaves like a base model — it
# echoes or rambles instead of following the instruction — and any "capacity" conclusion drawn from
# that is a conclusion about the harness, not the model. "auto" applies ChatML when the model name
# says instruct/chat and leaves base models alone; "none" forces raw completion.
CHATML = "<|im_start|>user\n{p}<|im_end|>\n<|im_start|>assistant\n"


def wrap(prompt: str) -> tuple[str, bool]:
    use = TEMPLATE == "chatml" or (
        TEMPLATE == "auto" and any(k in os.path.basename(MODEL).lower() for k in ("instruct", "chat"))
    )
    return (CHATML.format(p=prompt.strip()), True) if use else (prompt, False)


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        print("RESPONDER_ERROR: empty prompt", file=sys.stderr)
        return 1
    prompt, templated = wrap(raw)
    cmd = [
        CLI, "-m", MODEL, "-p", prompt, "-n", str(TOKENS), "-t", THREADS, "-c", CTX,
        "--temp", "0", "-no-cnv",
        "-lm", "none", "--no-warmup",
    ]
    if templated:
        # stop at the end-of-turn token instead of running to the token budget
        cmd += ["-r", "<|im_end|>"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=1800,
                             cwd=os.path.dirname(MODEL) or ".")
    except subprocess.TimeoutExpired:
        print("RESPONDER_ERROR: local model timed out", file=sys.stderr)
        return 1
    if out.returncode != 0:
        print(f"RESPONDER_ERROR: llama-cli rc={out.returncode}: {out.stderr.strip()[:200]}",
              file=sys.stderr)
        return 1
    text = out.stdout
    # llama.cpp writes timings to stderr; strip any leaked prompt echo and log noise from stdout
    if templated and "assistant" in text:
        # keep only what follows the assistant marker: the echo contains the instruction, and the
        # instruction itself contains "ACTION: ...", which the parser would otherwise score
        text = text.rsplit("assistant", 1)[1]
    if text.startswith(prompt):
        text = text[len(prompt):]
    text = re.sub(r"^(llama_|load_|print_info|main:).*$", "", text, flags=re.MULTILINE)
    # llama.cpp appends its own end-of-generation marker to the last line; the decision parser
    # requires the line to be exactly "ACTION: <word>", so this marker turns a correct answer into
    # an unscorable one. It is transport noise, not model output.
    text = re.sub(r"\[\s*end of text\s*\]", "", text, flags=re.IGNORECASE)
    text = text.replace("<|im_end|>", "").strip()
    if not text:
        print("RESPONDER_ERROR: empty content from the local model", file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
