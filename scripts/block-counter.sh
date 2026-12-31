#!/usr/bin/env bash
# Test runs must not add to the real usage numbers. The simulator uses the Mac's network settings, so every https request of the app goes through
# refuse-counter.py, which refuses the counter and lets the rest pass (store prices, updates). /etc/hosts is not enough: iOS follows the addresses in a
# host's HTTPS record past it. If the proxy ever dies the app has no https at all, so nothing is counted then either.
#   block-counter.sh        before the simulators boot
#   block-counter.sh report after the tests: how many requests were refused
set -eu
PORT=8877; LOG="$RUNNER_TEMP/counter-proxy.log"
if [ "${1:-}" = report ]; then
  echo "counter requests refused: $(grep -c refused "$LOG" 2>/dev/null || true), other https connections passed: $(grep -c passed "$LOG" 2>/dev/null || true)"; exit 0
fi
: > "$LOG"
nohup python3 "$(dirname "$0")/refuse-counter.py" "$PORT" "$LOG" > "$RUNNER_TEMP/counter-proxy.out" 2>&1 < /dev/null &
for _ in 1 2 3 4 5 6 7 8 9 10; do nc -z 127.0.0.1 "$PORT" 2>/dev/null && break; sleep 0.5; done
networksetup -listallnetworkservices | tail -n +2 | grep -v '^\*' | while read -r N; do
  sudo networksetup -setsecurewebproxy "$N" 127.0.0.1 "$PORT" < /dev/null
  sudo networksetup -setproxybypassdomains "$N" localhost 127.0.0.1 ::1 '*.local' < /dev/null
done
sleep 2
scutil --proxy | grep -q 'HTTPSEnable : 1' || { echo "the proxy is not set"; exit 1; }
[ "$(curl -s -m 15 -o /dev/null -w '%{http_connect}' -x "http://127.0.0.1:$PORT" https://peak-huni.example/ || true)" = 403 ] || { echo "the counter is NOT refused"; exit 1; }
curl -fs -m 30 -o /dev/null -x "http://127.0.0.1:$PORT" https://www.apple.com/ || { echo "other https does not pass"; exit 1; }
: > "$LOG"; echo "counter blocked, other https passes"
