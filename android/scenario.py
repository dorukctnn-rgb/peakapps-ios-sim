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
  ["shot", name]  ["back"]  ["scroll"]  ["wait", seconds]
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
        fatal, js, anr, _iap, full = c.logcat_errors()
        open(os.path.join(OUT, "logcat-errors.txt"), "w", encoding="utf-8").write(full)
        bad = sum(1 for x in checks if not x["ok"])
        json.dump({"pass": len(checks) - bad, "fail": bad, "fatal": len(fatal), "js": js[-20:], "anr": anr[-10:], "notes": notes, "checks": checks}, open(os.path.join(OUT, "report.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print(f"{len(checks) - bad} pass, {bad} fail")


main()
