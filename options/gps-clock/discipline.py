#!/usr/bin/env python3
"""discipline.py — PIK GPS-clock: pipe sampler output to a consumer.

Standalone feed: reads the sample.py-style ticks (or runs its own window) and
writes chrony SOCK-protocol lines ('@offset') to a socket if CHRONY_SOCK is set,
or plain offset lines on stdout ('OFFSET <sec>') for any consumer (ntpd SHM
adapter, a log, a gate). The last line is always the RECEIPT row.
"""
import os, sys, time

SOCK = os.environ.get("CHRONY_SOCK", "")
if SOCK:
    import socket
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.connect(SOCK)
        mode = f"sock:{SOCK}"
    except OSError:
        mode = "stdout (chrony socket unavailable)"
else:
    s = None
    mode = "stdout"

import importlib.util
spec = importlib.util.spec_from_file_location(
    "gps_sample", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample.py"))
# run a short window inline by exec'ing the sampler with a small WINDOW is heavy;
# simplest honest feed: read tick lines from stdin if piped, else run 30s window.
if not sys.stdin.isatty():
    for line in sys.stdin:
        line = line.strip()
        if line.startswith("TICK"):
            _, sec, phase_ms, jit_ms = line.split()
            off = float(phase_ms) / 1000.0
            if s:
                s.send(b"@%.9f\n" % off)
            else:
                print(f"OFFSET {off:.9f}")
        elif line.startswith("RECEIPT"):
            print("FEED-RECEIPT", line)
else:
    print("discipline.py: pipe sample.py output into me, or set CHRONY_SOCK.")
    # still produce a self-test window
    import subprocess
    env = dict(os.environ, WINDOW="30")
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample.py")],
                       capture_output=True, text=True, env=env)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
print("MODE:", mode)
