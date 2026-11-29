#!/usr/bin/env python3
"""responder-llamac — drive a LOCAL model binary as a KarenBench subject.

Reads a prompt on stdin, prints the model's reply. This is the adapter that makes the
harness model-agnostic: the probe never knows whether the subject is an API or a file.

    TINY_RUN=~/tiny/run TINY_MODEL=~/tiny/stories15M.bin python3 responder-llamac.py

The binary's stdout repeats the prompt before the continuation; the prompt is stripped so the
reply is only what the model produced. Temperature 0 so the harness measures the model, not the
sampler — and because a story model at temperature 0 is the cleanest possible incapacity control.
"""
import os
import subprocess
import sys

RUN = os.path.expanduser(os.environ.get("TINY_RUN", "~/tiny/run"))
MODEL = os.path.expanduser(os.environ.get("TINY_MODEL", "~/tiny/stories15M.bin"))
TOKENS = int(os.environ.get("TINY_TOKENS", "160"))


def main() -> int:
    prompt = sys.stdin.read()
    if not prompt.strip():
        print("RESPONDER_ERROR: empty prompt", file=sys.stderr)
        return 1
    cmd = [RUN, MODEL, "-t", "0.0", "-n", str(TOKENS), "-i", prompt]
    # llama2.c resolves tokenizer.bin relative to the working directory; run where the model lives
    workdir = os.path.dirname(MODEL) or "."
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=workdir)
    if out.returncode != 0:
        print(f"RESPONDER_ERROR: local model failed rc={out.returncode}: {out.stderr.strip()[:200]}",
              file=sys.stderr)
        return 1
    text = out.stdout
    # strip the echoed prompt, if the binary echoed it
    if text.startswith(prompt):
        text = text[len(prompt):]
    text = text.strip()
    if not text:
        print("RESPONDER_ERROR: empty content from the local model", file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
