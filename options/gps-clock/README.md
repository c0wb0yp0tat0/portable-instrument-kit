# GPS CLOCK — the PIK's optional discipline module (standalone)

Discipline ANY instrument's clock from the overhead GPS constellation with a
$20 dongle, no new hardware, no money — software only. **Optional, standalone:
no dongle = no verdict = NTP as it always was.** This module never requires
anything, never breaks a dongle-less seat, and never claims more than it
measured.

## The chain
GPS satellites' onboard atomic clocks → the dongle's second-aligned NMEA stream
→ `sample.py` (virtual PPS: min-of-window phase, honest jitter) → `discipline.py`
(chrony SOCK or plain OFFSET feed) → the instrument's clock. A `write-gate.sh`
lets any instrument REFUSE writes whose timestamps are not traceable to a
disciplined clock (provenance fail-closed, made standalone).

## The honesty table
| claim | bound | basis |
|---|---|---|
| second boundary from the receiver's own alignment | yes | sentence emission is 1PPS-aligned |
| virtual-PPS jitter over USB | ms-class (p50-p90 in the RECEIPT row) | measured each run, never assumed |
| real hardware PPS (M8T-class) | ns–µs | `detect.sh` returns PPS-REAL |
| NMEA "sentence arrival" as ns discipline | NEVER | the phase trap; we measure the phase |
| no dongle | VERDICT:NOT-FOUND, nothing changes | detector, never silent |

## Run
```sh
cd options/gps-clock
./detect.sh                       # VERDICT: NMEA-BOUNDARY-OK | PPS-REAL | NOT-FOUND
WINDOW=60 python3 sample.py       # virtual-PPS window + RECEIPT row (estimator register)
# feed a consumer:
python3 sample.py | CHRONY_SOCK=/run/chrony.gps.sock python3 discipline.py
# gate a timed write:
./write-gate.sh "$(./detect.sh)" 2026-12-03T02:15:00Z
```

## The write gate
`write-gate.sh` is the L0 provenance rule made portable: a stamp is only as
good as the clock that made it. REFUSE is the default for unverifiable stamps;
`-allow-unsigned yes` is the explicit opt-in for seats that accept NTP-only
stamps. Every refusal is logged with the verdict that caused it.

*Receipts land in this directory as they are produced. The public push waits
the operator's word.*
