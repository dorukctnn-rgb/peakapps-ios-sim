#!/usr/bin/env bash
# Runs crawl.py once per locale inside the emulator step of android-test.yml.
# THIS REPO IS PUBLIC: crawl output (screen texts, logcat, package name) goes to files in the evidence folder only;
# the log shows one line of counts per locale.
# usage: crawl-all.sh <apk> <meta dir with routes.txt + scheme.txt> <evidence dir> <minutes per locale> <locales comma list>
set -u
apk="$1"; meta="$2"; out="$3"; minutes="$4"; locales="$5"
here="$(cd "$(dirname "$0")" && pwd)"
scheme="$(cat "$meta/scheme.txt" 2>/dev/null || true)"
# the scripted check first (a new person on a fresh phone), then the free crawl
if [ -f "$meta/lock-scenario.json" ]; then
  mkdir -p "$out/lock"
  SCENARIO="$meta/lock-scenario.json" python3 "$here/scenario.py" --apk "$apk" --out "$out/lock" --minutes 30 --locale "${locales%%,*}" --scheme "$scheme" > "$out/lock/scenario.log" 2>&1
  echo "scripted check: rc $?, $(tail -n 1 "$out/lock/scenario.log" | grep -oE '^[0-9]+ pass, [0-9]+ fail$' || echo 'no result')"
fi
# the reminders: the system's permission question, the alarm list, the notification itself
if [ -f "$meta/notify-scenario.json" ]; then
  mkdir -p "$out/notify"
  SCENARIO="$meta/notify-scenario.json" python3 "$here/scenario.py" --apk "$apk" --out "$out/notify" --minutes 30 --locale "${locales%%,*}" --scheme "$scheme" > "$out/notify/scenario.log" 2>&1
  echo "reminder check: rc $?, $(tail -n 1 "$out/notify/scenario.log" | grep -oE '^[0-9]+ pass, [0-9]+ fail$' || echo 'no result')"
fi
# files through the system's own picker
if [ -f "$meta/pick-scenario.json" ]; then
  mkdir -p "$out/pick"
  SCENARIO="$meta/pick-scenario.json" python3 "$here/scenario.py" --apk "$apk" --out "$out/pick" --minutes 30 --locale "${locales%%,*}" --scheme "$scheme" > "$out/pick/scenario.log" 2>&1
  echo "file picker check: rc $?, $(tail -n 1 "$out/pick/scenario.log" | grep -oE '^[0-9]+ pass, [0-9]+ fail$' || echo 'no result')"
fi
IFS=',' read -ra LOCS <<< "$locales"
[ "${#LOCS[@]}" -gt 0 ] || LOCS=("")
for loc in "${LOCS[@]}"; do
  loc="$(printf '%s' "$loc" | tr -d ' ')"
  name="${loc:-default}"
  dir="$out/crawl-$name"
  mkdir -p "$dir"
  t0=$(date +%s)
  python3 "$here/crawl.py" --apk "$apk" --out "$dir" --minutes "$minutes" ${loc:+--locale "$loc"} \
    --routes "$meta/routes.txt" --scheme "$scheme" > "$dir/crawl.log" 2>&1
  rc=$?
  summary=$(python3 - "$dir/report.json" <<'PY'
import json, sys
try:
    r = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    print("no report")
    sys.exit(0)
if "stats" in r:
    s = r["stats"]
    print("screens %s, actions %s, crashes %s, js errors %s, routes shown %s/%s, left app %s" % (
        s.get("screens"), s.get("actions"), s.get("crashes"), s.get("jsErrors"), s.get("routesShown"), s.get("routes"), s.get("leftApp")))
elif "launch" in r:
    print("app did not start: %s" % ("crashed" if r["launch"] == "crashed" else "no crash in the log"))
else:
    print("unknown report")
PY
)
  echo "$name: rc $rc, $(( $(date +%s) - t0 )) s, $summary"
done
exit 0
