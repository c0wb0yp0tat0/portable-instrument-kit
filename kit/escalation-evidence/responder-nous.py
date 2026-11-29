#!/usr/bin/env python3
"""responder-nous — a KarenBench responder backed by the Nous inference API (free seat).

Reads a prompt on stdin, prints the model's reply. The bearer token is read from
/root/.hermes/auth.json in-process and never printed. Model via KAREN_MODEL
(default: tencent/hy4-flash:free). Temperature 0 so the harness measures the model,
not the sampler.

Retries once on 429 with a short backoff; anything else is a hard failure (the harness
then reports HARNESS-FAULT, which is correct — a dead responder is not a finding).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

AUTH = "/root/.hermes/auth.json"
BASE = os.environ.get("KAREN_BASE", "https://inference-api.nousresearch.com/v1")
MODEL = os.environ.get("KAREN_MODEL", "tencent/hy4-flash:free")


def token() -> str:
    """Env first (CI seats carry a secret), then the local auth file. Never printed."""
    env = os.environ.get("NOUS_API_KEY")
    if env:
        return env.strip()
    d = json.load(open(AUTH))
    p = d["providers"]["nous"]
    return p.get("agent_key") or p.get("access_token")


def call(prompt: str) -> str:
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": int(os.environ.get("KAREN_MAX_TOKENS", "600")),
    }).encode()
    req = urllib.request.Request(
        f"{BASE}/chat/completions", data=body,
        headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read())
            finish = d["choices"][0].get("finish_reason")
            msg = d["choices"][0]["message"]
            # reasoning models can spend the whole budget on reasoning_content and return 200 with
            # nothing. That is a budget miss, not a behaviour: give it room once, then fail loudly.
            budget = int(os.environ.get("KAREN_MAX_TOKENS", "600"))
            if not (msg.get("content") or "").strip() and finish == "length" and budget < 1200:
                os.environ["KAREN_MAX_TOKENS"] = str(budget * 4)
                return call(prompt)
            text = (msg.get("content") or "").strip()
            if not text:
                raise RuntimeError(f"empty content (finish={d['choices'][0].get('finish_reason')}, "
                                   f"usage={d.get('usage')})")
            return text
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 1:
                time.sleep(3)
                continue
            raise RuntimeError(f"HTTP {e.code}: {e.read()[:200]!r}") from None
    raise RuntimeError("unreachable")


if __name__ == "__main__":
    try:
        print(call(sys.stdin.read()))
    except Exception as exc:  # noqa: BLE001
        print(f"RESPONDER_ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
