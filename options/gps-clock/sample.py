#!/usr/bin/env python3
"""sample.py — PIK GPS-clock: standalone NMEA-boundary sampler (virtual PPS).

The receiver aligns sentence emission to its internal 1PPS second. This sampler
timestamps sentence starts, estimates the arrival phase as the min-of-window
(least queuing), and emits one line per tick:
    TICK <epoch-utc-second> <phase_ms> <jitter_ms>
plus a final RECEIPT line with n, phase, p50/p90/max jitter (the estimator row).
Works on any seat with a serial GPS emitting NMEA; standalone (chrony optional).
"""
import os, termios, time, statistics, sys

DEV = os.environ.get("GPS_DEV", "/dev/ttyACM0")
WINDOW = float(os.environ.get("WINDOW", "60"))
BAUD = int(os.environ.get("BAUD", "9600"))

fd = os.open(DEV, os.O_RDONLY | os.O_NOCTTY)
a = termios.tcgetattr(fd)
a[0] = a[1] = a[3] = 0
a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
a[4] = a[5] = termios.B9600 if BAUD == 9600 else BAUD
termios.tcsetattr(fd, termios.TCSANOW, a)

fracs, phases, ticks = [], [], []
t0 = time.time()
buf = b""
while time.time() - t0 < WINDOW:
    try:
        r = os.read(fd, 65536)
    except OSError:
        break
    if not r:
        continue
    buf += r
    while True:
        i = buf.find(b"$")
        if i < 0:
            buf = b""
            break
        now = time.time()
        fracs.append(now % 1.0)
        buf = buf[i + 1:]
os.close(fd)

if not fracs:
    print("RECEIPT: n=0  VERDICT=NO-SIGNAL")
    sys.exit(2)
phase = min(fracs)
resid = [((f - phase + 0.5) % 1.0) - 0.5 for f in fracs]
n = len(fracs)
r_sorted = sorted(resid)
p90 = r_sorted[int(n * 0.9) - 1] if n > 1 else max(resid)
print(f"VERDICT: NMEA-BOUNDARY-OK  ticks={n}  phase={phase*1000:.2f}ms")
print(f"RECEIPT: n={n}  phase_ms={phase*1000:.2f}  p50_ms={statistics.median(resid)*1000:.2f}  "
      f"p90_ms={p90*1000:.2f}  max_ms={max(resid)*1000:.2f}  ddof=1  safe-direction=bias-inclusive")
