#!/usr/bin/env python3
"""Scripted check on the emulator, next to the free crawl: the app repo brings store/play/lock-scenario.json, a list of steps.
Same arguments as crawl.py (its helpers are reused); SCENARIO = path of the step list.

Steps (one JSON array each; ids are React Native testIDs = Android resource-ids):
  ["clear"]              app data erased, app started (a new person)      ["restart"]            force-stop + start
  ["offline"]/["online"] airplane mode on / off                           ["open", "/route"]     deep link
  ["tap", id]            wait for it, tap it                              ["tapIf", id]          tap it when it is there
  ["tapPrefix", start]   tap the first element whose id starts so         ["repeat", n, [steps]]
  ["tapText", regex]     tap the first element with this text             ["type", id, "text"]
  ["see", id, note]      must be on screen within 25 s                    ["not", id, note]      must not be on screen now
  ["seeAny", [ids], note]                                                 ["seeText", regex, note]
  ["shot", name]  ["back"]  ["scroll"]  ["wait", seconds]  ["find", id]  scroll down until it is on screen
Reminders (Android 13+):
  ["quiet"]              notifications not allowed and not asked yet, app data erased, app started
  ["permission", "allow"|"deny", note]   the system's own notification question must be open now: photographed, then answered
  ["alarms", n, note]    at least n reminders of the app stand in the alarm list, 0 = none at all (alarms-<k>.txt: only their times)
  ["ring", regex, note]  the clock goes past the first reminder: it must appear in the shade with this text; tapped, the app opens
Files (the system's own file picker):
  ["push", file]         store/play/test-files/<file> of the app repo goes into the phone's Downloads
  ["big", name, MB]      a file of that size appears in Downloads (random bytes, no list)
  ["pick", name, note]   the picker must be open: photographed, the file is found in it (Recent, then Downloads) and tapped
Every "see"/"not" is one check. Output: lock/report.json + lock/*.png (private evidence branch only).
Exit code 0 even when checks fail (the report is the result). Standard library only.
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crawl as c  # noqa: E402  (reads the same command line)

OUT = c.A.out
checks, notes = [], []
pkg = None


def rid_match(n, want):
    r = n.get("resource-id", "")
    return r == want or r.endswith("/" + want)


def visible(root, want):
    for n in c.nodes(root):
        b = c.bounds(n)
        if b and rid_match(n, want) and b[1] < c.SCREEN[1] and b[3] > 0 and b[0] < c.SCREEN[0]:
            return b
    return None


def by_prefix(root, start):
    for n in c.nodes(root):
        b = c.bounds(n)
        if b and n.get("resource-id", "").split("/")[-1].startswith(start) and n.get("enabled") == "true" and b[1] < c.SCREEN[1]:
            return b
    return None


def text_at(root, rx):
    for n in c.nodes(root):
        b = c.bounds(n)
        if b and n.get("package") == pkg and re.search(rx, (n.get("text") or "") + " " + (n.get("content-desc") or ""), re.I):
            return b
    return None


def until(fn, seconds):
    end = time.time() + seconds
    while True:
        root = c.dump()
        guard = 0
        while root is not None and guard < 3 and c.handle_foreign(root, pkg):
            guard += 1
            root = c.dump()
        hit = fn(root) if root is not None else None
        if hit or time.time() > end:
            return hit
        time.sleep(1)


def shot(name):
    c.sh(f'adb exec-out screencap -p > "{os.path.join(OUT, name)}.png"', timeout=60)


def check(ok, what, note):
    checks.append({"ok": bool(ok), "check": what, "note": note})
    print("PASS" if ok else "FAIL", what, note, flush=True)
    if not ok:
        shot(f"fail-{len(checks):02d}")


def middle(b):
    return (b[0] + b[2]) // 2, (max(b[1], 0) + min(b[3], c.SCREEN[1])) // 2


def airplane(on):
    c.adb(f"shell cmd connectivity airplane-mode {'enable' if on else 'disable'}")
    time.sleep(3 if on else 8)


def answer(want):
    """The system's notification question, before anything else can answer it."""
    end = time.time() + 20
    while time.time() < end:
        root = c.dump()
        if root is not None and "permissioncontroller" in (c.top_package(root) or ""):
            for n in c.nodes(root):
                if n.get("resource-id", "").endswith("permission_allow_button" if want == "allow" else "permission_deny_button"):
                    b = c.bounds(n)
                    if b:
                        shot(f"permission-{len(checks) + 1:02d}-{want}")
                        c.tap(*middle(b))
                        time.sleep(2)
                        return True
        time.sleep(0.7)
    return False


def alarms():
    """Times (ms) of the app's own reminders in the system's alarm list."""
    out, mine = [], False
    for line in c.adb("shell dumpsys alarm", timeout=60).splitlines():
        if re.search(r"(RTC|ELAPSED)(_WAKEUP)? #\d+: ", line):
            mine = pkg in line
            when = re.search(r"origWhen[= ](\d{12,14})\b", line)
            hit = int(when.group(1)) if when else None
        elif mine and "expo.modules.notifications" in line:
            out.append(hit)
        elif mine and out and out[-1] is None:
            when = re.search(r"origWhen=(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", line)
            if when:
                out[-1] = when.group(1)
    return out


def device_ms(value):
    if isinstance(value, int):
        return value
    return int(c.adb(f"shell \"date -d '{value}' +%s\"").strip() or 0) * 1000


def set_clock(ms):
    c.adb("shell settings put global auto_time 0")
    c.adb("root")
    time.sleep(2)
    c.wait_boot()
    c.adb(f"shell date @{ms // 1000}")
    c.adb("shell am broadcast -a android.intent.action.TIME_SET")
    time.sleep(2)


def ring(rx, note):
    times = [device_ms(t) for t in alarms() if t]
    if not times:
        return check(False, "a reminder rings", "no reminder in the alarm list")
    c.adb("shell input keyevent 3")
    time.sleep(2)
    # a jump of days wakes every waiting job of the phone at once: first to ten minutes before, let that settle;
    # then to half a minute before its latest moment. Android hands over an inexact wake-up alarm only when that moment
    # (one hour after the asked time) comes; a jump far past it leaves the alarm without one, and then nothing rings.
    set_clock(min(times) - 600_000)
    time.sleep(90)
    c.adb("logcat -c")
    set_clock(min(times) + 3600_000 - 30_000)
    hit, began = None, time.time()
    c.adb("shell cmd statusbar expand-notifications")
    while time.time() - began < 300:
        root = c.dump()
        hit = next((c.bounds(n) for n in c.nodes(root) if c.bounds(n) and not n.get("resource-id", "").endswith("app_name_text") and re.search(rx, n.get("text") or "", re.I)), None) if root is not None else None
        if hit:
            break
        time.sleep(3)
        c.adb("shell cmd statusbar expand-notifications")
    shot("reminder")
    open(os.path.join(OUT, "notification.txt"), "w", encoding="utf-8").write("\n".join(x for x in c.adb("shell dumpsys notification --noredact").splitlines() if pkg in x or "android.t" in x)[:20000])
    # what became of the alarm: still waiting, delivered late, or delivered without a notification (private evidence only)
    waited = int(time.time() - began)
    lines = c.adb("shell dumpsys alarm", timeout=60).splitlines()
    keep = sorted({j for i, x in enumerate(lines) if pkg in x for j in range(max(0, i - 1), min(len(lines), i + 6))})
    log = [x for x in c.adb("logcat -d", timeout=60).splitlines() if pkg in x or re.search(r"expo-notif|NotificationService|BroadcastQueue|FATAL", x)]
    open(os.path.join(OUT, "ring.txt"), "w", encoding="utf-8").write("\n".join([f"waited {waited} s", c.adb("shell date").strip()] + [lines[j] for j in keep][:200] + ["---- log"] + log[:400]))
    check(hit, f"reminder in the shade: {rx}", f"{note} ({waited} s)")
    if hit:
        c.tap(*middle(hit))
        time.sleep(8)
        shot("reminder-tapped")
        root = c.dump()
        check(root is not None and c.top_package(root) == pkg, "a tap on the reminder opens the app", c.top_package(root) if root is not None else "")
    else:
        c.adb("shell cmd statusbar collapse")


def scan():
    c.adb("shell content call --uri content://media --method scan_volume --arg external_primary", timeout=60)
    time.sleep(2)


def in_picker(root):
    return root is not None and "documentsui" in (c.top_package(root) or "")


def picker_hit(root, rx, field="text"):
    for n in c.nodes(root):
        b = c.bounds(n)
        if b and "documentsui" in (n.get("package") or "") and re.search(rx, n.get(field) or "", re.I):
            return b
    return None


def pick(name, note):
    """Works on the picker directly: until() would leave a screen that is not the app's."""
    end = time.time() + 25
    root = c.dump()
    while not in_picker(root) and time.time() < end:
        time.sleep(1)
        root = c.dump()
    check(in_picker(root), "the system file picker opens", note)
    if not in_picker(root):
        return
    want = "^" + re.escape(name) + "$"
    hit = None
    for turn in range(3):
        for _ in range(4):
            root = c.dump()
            hit = picker_hit(root, want) if in_picker(root) else None
            if hit:
                break
            time.sleep(1.5)
        if hit or turn == 2:
            break
        if turn == 0:
            drawer = picker_hit(root, "show roots|navigation", "content-desc")
            if drawer:
                c.tap(*middle(drawer))
                time.sleep(2)
                down = picker_hit(c.dump(), "^downloads?$")
                if down:
                    c.tap(*middle(down))
                    time.sleep(2)
        else:
            c.scroll()
    shot(f"picker-{len(checks):02d}")
    check(hit, f"{name} is in the picker", note)
    if hit:
        c.tap(*middle(hit))
        end = time.time() + 60
        while in_picker(c.dump()) and time.time() < end:
            time.sleep(1)
    else:
        c.adb("shell input keyevent 4")
    time.sleep(2)


def run(step):
    op, args = step[0], step[1:]
    note = args[-1] if op in ("see", "not", "seeAny", "seeText") and len(args) > 1 else ""
    if op == "clear":
        c.adb(f"shell pm clear {pkg}")
        c.launch(pkg)
    elif op == "restart":
        c.launch(pkg)
    elif op in ("offline", "online"):
        airplane(op == "offline")
        state = c.adb("shell cmd connectivity airplane-mode").strip()
        notes.append(f"airplane mode: {state}")
        if op == "offline":
            check("enabled" in state, "airplane mode is on", state)
    elif op == "open":
        c.open_route(pkg, args[0])
    elif op == "tap":
        b = until(lambda r: visible(r, args[0]), 25)
        if b:
            c.tap(*middle(b))
            time.sleep(1.5)
        else:
            check(False, f"tap {args[0]}", "not on screen")
    elif op == "tapIf":
        b = until(lambda r: visible(r, args[0]), args[1] if len(args) > 1 else 4)
        if b:
            c.tap(*middle(b))
            time.sleep(1.5)
    elif op == "tapPrefix":
        b = until(lambda r: by_prefix(r, args[0]), 25)
        if b:
            c.tap(*middle(b))
            time.sleep(1.5)
        else:
            check(False, f"tap {args[0]}*", "not on screen")
    elif op == "repeat":
        for _ in range(args[0]):
            for inner in args[1]:
                run(inner)
    elif op == "tapText":
        b = until(lambda r: text_at(r, args[0]), 25)
        if b:
            c.tap(*middle(b))
            time.sleep(1.5)
        else:
            check(False, f"tap text {args[0]}", "not on screen")
    elif op == "type":
        b = until(lambda r: visible(r, args[0]), 25)
        if b:
            c.tap(*middle(b))
            time.sleep(1)
            c.adb(f"shell input text \"{args[1].replace(' ', '%s')}\"")
            c.adb("shell input keyevent 111")
            time.sleep(1.5)
        else:
            check(False, f"type into {args[0]}", "not on screen")
    elif op == "see":
        check(until(lambda r: visible(r, args[0]), 25), f"see {args[0]}", note)
    elif op == "seeAny":
        check(until(lambda r: next((visible(r, i) for i in args[0] if visible(r, i)), None), 25), f"see one of {args[0]}", note)
    elif op == "seeText":
        check(until(lambda r: text_at(r, args[0]), 25), f"see text {args[0]}", note)
    elif op == "not":
        check(not visible(c.dump(), args[0]), f"not {args[0]}", note)
    elif op == "shot":
        time.sleep(1)
        shot(args[0])
    elif op == "back":
        c.adb("shell input keyevent 4")
        time.sleep(2)
    elif op == "scroll":
        c.scroll()
        time.sleep(1)
    elif op == "find":
        for _ in range(12):
            b = until(lambda r: visible(r, args[0]), 1)
            if b and b[3] - b[1] > 20 and b[3] < c.SCREEN[1] * 0.93:
                break
            c.scroll()
            time.sleep(1)
        else:
            check(False, f"find {args[0]}", "not on screen after 12 scrolls")
    elif op == "quiet":
        c.adb(f"shell pm clear {pkg}")
        c.adb(f"shell pm revoke {pkg} android.permission.POST_NOTIFICATIONS")
        c.adb(f"shell pm clear-permission-flags {pkg} android.permission.POST_NOTIFICATIONS user-set user-fixed")
        c.launch(pkg)
    elif op == "permission":
        check(answer(args[0]), f"the phone asks about notifications ({args[0]})", args[1] if len(args) > 1 else "")
    elif op == "alarms":
        time.sleep(3)
        found = alarms()
        open(os.path.join(OUT, f"alarms-{len(checks) + 1:02d}.txt"), "w", encoding="utf-8").write("\n".join(map(str, found)))
        check(len(found) >= args[0] if args[0] else not found, f"at least {args[0]} reminders planned" if args[0] else "no reminder planned", f"{args[1]}: {len(found)}")
    elif op == "ring":
        ring(args[0], args[1])
    elif op == "push":
        src = os.path.join(os.path.dirname(os.environ["SCENARIO"]), "test-files", args[0])
        c.sh(f'adb push "{src}" "/sdcard/Download/{args[0]}"')
        scan()
    elif op == "big":
        c.adb(f"shell dd if=/dev/urandom of=/sdcard/Download/{args[0]} bs=1048576 count={int(args[1])}", timeout=120)
        scan()
        notes.append("big file: " + c.adb(f"shell ls -l /sdcard/Download/{args[0]}").strip())
    elif op == "pick":
        pick(args[0], args[1] if len(args) > 1 else "")
    elif op == "wait":
        time.sleep(float(args[0]))
    else:
        check(False, f"unknown step {op}", "")


def main():
    global pkg
    steps = json.load(open(os.environ["SCENARIO"], encoding="utf-8"))
    c.wait_boot()
    size = re.findall(r"(\d+)x(\d+)", c.adb("shell wm size"))
    if size:
        c.SCREEN[0], c.SCREEN[1] = map(int, size[-1])
    c.set_locale(c.A.locale)
    pkg = c.package_of(c.A.apk)
    c.sh(f'adb install -r -g "{c.A.apk}"', timeout=600)
    c.adb("logcat -c")
    try:
        for step in steps:
            run(step)
            if not c.alive(pkg):
                check(False, "app is running", f"dead after {step}")
                c.launch(pkg)
    finally:
        airplane(False)
        if any(s[0] == "ring" for s in steps):
            set_clock(int(time.time() * 1000))
            c.adb("shell settings put global auto_time 1")
        fatal, js, anr, _iap, full = c.logcat_errors()
        open(os.path.join(OUT, "logcat-errors.txt"), "w", encoding="utf-8").write(full)
        bad = sum(1 for x in checks if not x["ok"])
        json.dump({"pass": len(checks) - bad, "fail": bad, "fatal": len(fatal), "js": js[-20:], "anr": anr[-10:], "notes": notes, "checks": checks}, open(os.path.join(OUT, "report.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print(f"{len(checks) - bad} pass, {bad} fail")


main()
