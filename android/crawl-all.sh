#!/usr/bin/env bash
# Runs crawl.py once per locale inside the emulator step of android-test.yml.
# THIS REPO IS PUBLIC: crawl output (screen texts, logcat, package name) goes to files in the evidence folder only;
# the log shows one line of counts per locale.
# usage: crawl-all.sh <apk> <meta dir with routes.txt + scheme.txt> <evidence dir> <minutes per locale> <locales comma list>
set -u
apk="$1"; meta="$2"; out="$3"; minutes="$4"; locales="$5"
here="$(cd "$(dirname "$0")" && pwd)"
scheme="$(cat "$meta/scheme.txt" 2>/dev/null || true)"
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
