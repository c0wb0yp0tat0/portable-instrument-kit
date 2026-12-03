#!/bin/sh
# detect.sh — PIK GPS-clock: classify the dongle before anything runs.
# Verdicts: PPS-REAL | TIM-TP-OK | NMEA-BOUNDARY-OK | UNSUPPORTED | NOT-FOUND
set -u
DEV="${GPS_DEV:-/dev/ttyACM0}"
V="NOT-FOUND"
if [ -e /dev/pps0 ]; then
    timeout 4 ppstest /dev/pps0 2>/dev/null | grep -q "pulse" && V="PPS-REAL"
fi
if [ "$V" = "NOT-FOUND" ] && [ -e "$DEV" ]; then
    lsusb 2>/dev/null | grep -qi "u-blox" && V="NMEA-BOUNDARY-OK" || V="UNSUPPORTED"
fi
printf 'VERDICT: %s  (dev=%s, utc=%s)\n' "$V" "$DEV" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
[ "$V" = "NOT-FOUND" ] && exit 3 || exit 0
