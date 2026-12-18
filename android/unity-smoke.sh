#!/usr/bin/env bash
# Unity smoke: install, launch, wait, screenshot, tap PLAY, let the round run, collect filtered logcat.
# Prints only short summary lines (public log); full logcat stays in the 1-day evidence artifact.
APK="$1"; OUT="$2"
mkdir -p "$OUT"
PKG=com.peakapps.ropecrew
shot() { adb exec-out screencap -p > "$OUT/$1.png" 2>/dev/null; echo "shot $1 ($(stat -c %s "$OUT/$1.png" 2>/dev/null) bytes)"; }
alive() { adb shell pidof "$PKG" 2>/dev/null | tr -d '\r'; }
# The software GPU of the emulator can raise "isn't responding" dialogs (GPU fence stalls); press Wait and log it.
# Wait button on this 1080x2400 profile (from a run-2 screenshot): 320,1364.
dismiss() {
  local w
  w=$(adb shell dumpsys window windows 2>/dev/null | grep -o "Application Not Responding: [A-Za-z0-9_.]*" | head -1)
  if [ -n "$w" ]; then
    echo "$(date -u +%T) $w -> Wait" >> "$OUT/dialogs.txt"
    adb shell input tap 320 1364; sleep 2
  fi
}
mark() { echo "$(date -u +%T) $*" >> "$OUT/timeline.txt"; adb shell log -t SMOKE "$*" >/dev/null 2>&1; }

{ echo "abilist: $(adb shell getprop ro.product.cpu.abilist | tr -d '\r')"
  echo "native.bridge: $(adb shell getprop ro.dalvik.vm.native.bridge | tr -d '\r')"
  echo "sdk: $(adb shell getprop ro.build.version.sdk | tr -d '\r')"
  echo "wm size: $(adb shell wm size | tr -d '\r')"; } > "$OUT/device.txt"
cat "$OUT/device.txt"

adb root >/dev/null 2>&1; sleep 3; adb wait-for-device
adb shell settings put global anr_show_background 1 >/dev/null 2>&1
adb shell settings put secure immersive_mode_confirmations confirmed >/dev/null 2>&1
# The starved emulator raises "Pixel Launcher isn't responding" over the game; the launcher and the Google app are
# not needed for the test (the game is started by package name).
for p in com.google.android.apps.nexuslauncher com.google.android.googlequicksearchbox; do
  adb shell pm disable-user --user 0 "$p" >/dev/null 2>&1 && echo "disabled $p" >> "$OUT/device.txt"
done
adb logcat -b all -c
adb logcat -b main,system,crash,events -v threadtime > "$OUT/logcat-full.txt" 2>&1 &
LPID=$!

mark install
adb install -r -g "$APK" > "$OUT/install.txt" 2>&1
echo "install: $(tail -1 "$OUT/install.txt" | tr -d '\r')"
T0=$(date +%s)
: > "$OUT/alive.txt"; : > "$OUT/dialogs.txt"
check() { local p; p=$(alive); echo "$(( $(date +%s) - T0 ))s pid=${p:-NONE}" >> "$OUT/alive.txt"; }
# A cold first start under ARM translation + software GPU can exceed the 5 s input ANR limit; relaunch up to 3 times
# and record every attempt (attempt 1 result is the honest cold-start signal).
: > "$OUT/launches.txt"
for a in 1 2 3; do
  mark "launch $a"
  adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 > /dev/null 2>&1
  T0=$(date +%s)
  sleep 15; check; shot "01-boot-a$a"
  sleep 20; check
  if [ -n "$(alive)" ]; then echo "attempt $a: alive after 35 s" >> "$OUT/launches.txt"; break; fi
  echo "attempt $a: process gone within 35 s" >> "$OUT/launches.txt"
done
cat "$OUT/launches.txt"
shot 02-loading
REST=$(( WAIT_SECS - 35 )); [ "$REST" -gt 0 ] && sleep "$REST"
dismiss; check; shot 03-menu
adb shell dumpsys activity activities 2>/dev/null | grep -E "mResumedActivity|topResumedActivity" | head -2 > "$OUT/top-activity.txt"

dismiss
mark "tap PLAY $TAP_X $TAP_Y"
adb shell input tap "$TAP_X" "$TAP_Y"
sleep 3; dismiss; adb shell input tap "$TAP_X" "$TAP_Y"
sleep 5; shot 04-after-tap
check
# drive a little: left-thumb drag forward a few times (joystick), the round runs either way
END=$(( $(date +%s) + ROUND_SECS ))
i=0
while [ "$(date +%s)" -lt "$END" ]; do
  i=$((i+1))
  dismiss
  adb shell input swipe 270 1950 270 1650 4000 >/dev/null 2>&1
  sleep 6
  check
  [ "$i" = 2 ] && shot 05-round-20s
  [ "$i" = 5 ] && shot 06-round-50s
  [ "$i" -gt 5 ] && [ $((i % 6)) = 0 ] && shot "06-round-i$i"
done
dismiss; shot 07-round-end
sleep 5; check
P=$(alive)
if [ -n "$P" ]; then echo "alive at end: yes (pid $P)"; else echo "alive at end: NO"; fi | tee "$OUT/verdict.txt"
mark end
adb shell dumpsys dropbox 2>/dev/null | grep -E "data_app_(crash|anr|native_crash)|SYSTEM_TOMBSTONE" > "$OUT/dropbox.txt"
adb shell dumpsys meminfo "$PKG" 2>/dev/null | grep -E "TOTAL( PSS)?:|TOTAL " | head -2 > "$OUT/meminfo.txt"
adb shell 'ls -1 /data/anr' > "$OUT/anr-list.txt" 2>&1
for f in $(adb shell 'grep -l ropecrew /data/anr/* 2>/dev/null' | tr -d '\r'); do
  adb shell "sed -n '1,400p' $f" > "$OUT/anr-trace-$(basename "$f").txt" 2>&1
done
kill "$LPID" 2>/dev/null; sleep 1

L="$OUT/logcat-full.txt"
grep -E "am_anr|am_crash|am_finish_activity|am_destroy_activity|am_proc_died|am_kill|wm_finish_activity|wm_destroy_activity" "$L" | grep -iE "ropecrew|$PKG" > "$OUT/events-app.txt"
grep -E " F |FATAL|AndroidRuntime|ANR in|Application Not Responding|signal [0-9]+ \(SIG|tombstone|libc +: Fatal|DEBUG +: " "$L" > "$OUT/crash.txt"
grep -E " Unity +: " "$L" > "$OUT/unity.txt"
grep -iE "exception|error" "$OUT/unity.txt" > "$OUT/unity-errors.txt"
grep -E " E Unity|E CRASH|E libEGL|E Adreno|E emuglGLESv2|E IL2CPP|NullReference|MissingReference|IndexOutOfRange" "$L" | grep -v "SMOKE" > "$OUT/errors-e.txt"
grep -iE "fps|frame ?time|Skipped [0-9]+ frames|KPPERF" "$L" | grep -iE "unity|$PKG|Choreographer|KP" > "$OUT/fps.txt"
grep -E "Unity +: KP" "$L" > "$OUT/kp-lines.txt"
grep -iE "ndk_translation|native bridge|houdini" "$L" | head -20 > "$OUT/bridge.txt"
echo "lines: logcat $(wc -l < "$L"), crash/fatal $(wc -l < "$OUT/crash.txt"), unity $(wc -l < "$OUT/unity.txt"), unity err/exc $(wc -l < "$OUT/unity-errors.txt"), E-level app $(wc -l < "$OUT/errors-e.txt"), fps $(wc -l < "$OUT/fps.txt"), dropbox $(wc -l < "$OUT/dropbox.txt")"
cat "$OUT/alive.txt" | tr '\n' ';'; echo
exit 0
