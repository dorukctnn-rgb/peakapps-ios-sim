#!/usr/bin/env bash
# Android part of block-counter.sh: the emulator's https goes through refuse-counter.py, which refuses the usage counter and lets the rest pass.
# If the proxy ever dies the app has no https at all, so nothing is counted then either.
#   block-counter-android.sh        with the emulator booted, before any app is installed
#   block-counter-android.sh report after the tests: how many requests were refused
set -eu
PORT=8877; LOG="$RUNNER_TEMP/counter-proxy.log"
if [ "${1:-}" = report ]; then
  echo "counter requests refused: $(grep -c refused "$LOG" 2>/dev/null || true), other https connections passed: $(grep -c passed "$LOG" 2>/dev/null || true)"; exit 0
fi
: > "$LOG"
nohup python3 "$(dirname "$0")/refuse-counter.py" "$PORT" "$LOG" > "$RUNNER_TEMP/counter-proxy.out" 2>&1 < /dev/null &
for _ in 1 2 3 4 5 6 7 8 9 10; do nc -z 127.0.0.1 "$PORT" 2>/dev/null && break; sleep 0.5; done
adb wait-for-device
adb shell settings put global http_proxy "10.0.2.2:$PORT"
[ "$(adb shell settings get global http_proxy | tr -d '\r')" = "10.0.2.2:$PORT" ] || { echo "the proxy is not set on the emulator"; exit 1; }
[ "$(curl -s -m 15 -o /dev/null -w '%{http_connect}' -x "http://127.0.0.1:$PORT" https://peak-huni.example/ || true)" = 403 ] || { echo "the counter is NOT refused"; exit 1; }
curl -fs -m 30 -o /dev/null -x "http://127.0.0.1:$PORT" https://www.google.com/ || { echo "other https does not pass"; exit 1; }
: > "$LOG"; echo "counter blocked on the emulator, other https passes"
