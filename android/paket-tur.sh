#!/usr/bin/env bash
# Emulator part of android-paket.yml: (1) the unshrunk build is installed and used for a few minutes, the shrunk build is
# installed over it (what a user's update does), (2) the opening screen is photographed frame by frame, light and dark,
# (3) the scripted check and the crawl of crawl-all.sh on the shrunk build.
# THIS REPO IS PUBLIC: only counts are printed; pictures and logs go to the evidence folder (private repo).
# usage: paket-tur.sh <before.apk> <after.apk> <meta dir> <evidence dir> <minutes per locale> <locales>
set -u
before="$1"; after="$2"; meta="$3"; out="$4"; minutes="$5"; locales="$6"
here="$(cd "$(dirname "$0")" && pwd)"
scheme="$(cat "$meta/scheme.txt" 2>/dev/null || true)"
aapt="$(ls "$ANDROID_HOME"/build-tools/*/aapt2 | sort -V | tail -1)"
pkg="$("$aapt" dump packagename "$after")"
adb wait-for-device
adb logcat -G 16M
fatals() { adb logcat -d -b crash | grep -cE "FATAL EXCEPTION|Fatal signal" || true; }

mkdir -p "$out/upgrade" "$out/opening"
# with upgrade-old.json + upgrade-new.json of the app repo: what a user made in the old version must still be there in the new one
if [ -f "$meta/upgrade-old.json" ] && [ -f "$meta/upgrade-new.json" ]; then
  for v in old new; do
    mkdir -p "$out/upgrade/$v"; apk="$before"; [ "$v" = new ] && apk="$after"
    SCENARIO="$meta/upgrade-$v.json" python3 "$here/scenario.py" --apk "$apk" --out "$out/upgrade/$v" --minutes 30 --locale "${locales%%,*}" --scheme "$scheme" > "$out/upgrade/$v/scenario.log" 2>&1; rc=$?
    adb shell dumpsys package "$pkg" | grep -E "versionName|versionCode|firstInstallTime|lastUpdateTime" > "$out/upgrade/$v/version.txt"
    echo "upgrade, $v version: rc $rc, $(tail -n 1 "$out/upgrade/$v/scenario.log" | grep -oE '^[0-9]+ pass, [0-9]+ fail$' || echo 'no result')"
  done
else
python3 "$here/crawl.py" --apk "$before" --out "$out/upgrade/before" --minutes 3 --routes "$meta/routes.txt" --scheme "$scheme" > "$out/upgrade/before.log" 2>&1
adb shell am force-stop "$pkg"
adb exec-out run-as "$pkg" true >/dev/null 2>&1
adb logcat -b all -c
fi
if adb install -r -g "$after" > "$out/upgrade/install.txt" 2>&1; then echo "update over the old build: installed"; else echo "update over the old build: INSTALL FAILED"; fi
adb shell monkey -p "$pkg" -c android.intent.category.LAUNCHER 1 > /dev/null 2>&1
sleep 15
adb exec-out screencap -p > "$out/upgrade/after-update.png"
adb shell am force-stop "$pkg"; sleep 1
adb shell monkey -p "$pkg" -c android.intent.category.LAUNCHER 1 > /dev/null 2>&1
sleep 10
adb exec-out screencap -p > "$out/upgrade/after-update-2.png"
adb logcat -d > "$out/upgrade/full.txt"
grep -E "FATAL EXCEPTION|Fatal signal|ReactNativeJS|Purchases|AndroidRuntime|ClassNotFound|NoSuchMethod|NoSuchField|NoClassDef|InvalidClass" "$out/upgrade/full.txt" | tail -n 400 > "$out/upgrade/logcat.txt"; rm -f "$out/upgrade/full.txt"
echo "update over the old build: running $([ -n "$(adb shell pidof "$pkg")" ] && echo yes || echo NO), fatal lines $(fatals)"

for mode in no yes; do
  adb shell cmd uimode night "$mode" > /dev/null 2>&1
  for start in 1 2; do
    adb shell am force-stop "$pkg"; adb shell input keyevent 3; sleep 3
    adb shell screenrecord --time-limit 8 --bit-rate 8000000 /sdcard/open.mp4 > /dev/null 2>&1 &
    sleep 1.5
    adb shell monkey -p "$pkg" -c android.intent.category.LAUNCHER 1 > /dev/null 2>&1
    wait
    sleep 1
    adb pull /sdcard/open.mp4 "$RUNNER_TEMP/open.mp4" > /dev/null 2>&1
  done
  ffmpeg -loglevel error -y -i "$RUNNER_TEMP/open.mp4" -vf "fps=5,scale=270:-1,tile=10x4" -frames:v 1 "$out/opening/night-$mode.png" < /dev/null 2>/dev/null
done
adb shell cmd uimode night no > /dev/null 2>&1
echo "opening frames: $(ls "$out/opening" | wc -l)"
adb uninstall "$pkg" > /dev/null 2>&1
adb logcat -b all -c

bash "$here/crawl-all.sh" "$after" "$meta" "$out" "$minutes" "$locales"
adb logcat -d | grep -E "Purchases|BillingClient|ClassNotFound|NoSuchMethod|NoSuchField|NoClassDef|InvalidClass" | tail -n 300 > "$out/reflection-and-billing.txt"
echo "missing class or method lines: $(grep -cE "ClassNotFound|NoSuchMethod|NoSuchField|NoClassDef|InvalidClass" "$out/reflection-and-billing.txt" || true)"
exit 0
