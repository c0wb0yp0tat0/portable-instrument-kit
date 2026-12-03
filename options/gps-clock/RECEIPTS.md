# GPS CLOCK — bench receipts (2026-12-03, pve1, dongle 1546:01a7 u-blox 7)

All runs: standalone module, ddof=1, bias-inclusive, UTC.

| run | n | phase | p50 | p90 | max | verdict |
|---|---|---|---|---|---|---|
| 30 s | 13 | 80.24 ms | 5.80 ms | 7.83 ms | 14.01 ms | NMEA-BOUNDARY-OK |
| 120 s | 176 | 77.22 ms | 9.29 ms | 13.37 ms | 18.13 ms | NMEA-BOUNDARY-OK |

Write gate: ALLOW under a disciplined verdict; REFUSE under NOT-FOUND (provenance fail-closed).
Feed: stdout OFFSET lines verified; chrony SOCK mode wires but pve1's chrony driver did not
consume samples on this seat (named HARNESS-FAULT, five routes attempted; NTP base healthy —
the integration is the open item, not the module).
Portability: dongle-less seat → VERDICT:NOT-FOUND, exit 3, nothing changes (verified on chip armv7l).
Full receipt row (estimator register): n, phase, p50/p90/max, ddof, safe-direction=bias-inclusive.
