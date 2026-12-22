#!/usr/bin/env python3
"""Android UI crawler for release APKs on an emulator.

Phase A: drive the first-run flow to the end: fill empty fields, tap the forward button (Continue/Next/Let's play...,
         or the main call-to-action at the bottom), leave paywalls by their close/later button or Back, stop at a tab bar.
Phase B: open every expo-router route by deep link (routes.txt + scheme.txt made from the source in CI), now that the
         first run is finished and the app no longer redirects to its welcome screen.
Phase C: from the home screen and every route, tap each clickable element (forward buttons first), scroll, type into
         fields, allow permission dialogs, and record crashes (process death / FATAL EXCEPTION), React Native JS errors,
         ANRs, a screenshot + UI dump of every distinct screen and the path that reached it.

Usage (adb + a booted emulator):
  python3 crawl.py --apk app.apk --out out/app [--minutes 12] [--routes routes.txt --scheme guppi] [--locale tr-TR]
Exit code 0 even when problems are found (the report is the result); 2 when the app cannot be installed or launched.
Standard library only. RN testID shows up as the Android resource-id.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

P = argparse.ArgumentParser()
P.add_argument("--apk", required=True)
P.add_argument("--out", required=True)
P.add_argument("--minutes", type=float, default=12)
P.add_argument("--max-actions", type=int, default=600)
P.add_argument("--locale", default="")
P.add_argument("--routes", default="")
P.add_argument("--scheme", default="")
A = P.parse_args()
os.makedirs(os.path.join(A.out, "screens"), exist_ok=True)

DANGER = re.compile(r"(delete all|erase all|reset all|delete everything|sign out|log out|hepsini sil|tüm verileri sil|her şeyi sil|sıfırla|alles löschen|tout effacer|borrar todo|elimina tutto|apagar tudo)", re.I)
FORWARD = re.compile(
    r"^\s*(get started|continue|next|start|begin|let'?s (go|play|start|begin)|play|done|finish|save|create|add|ok|okay|got it|allow|enable|accept|i agree|agree|build my plan|"
    r"skip for now|skip|not now|maybe later|later|no thanks|close|devam|başla|başlat|ileri|tamam|kaydet|oluştur|ekle|atla|şimdi değil|daha sonra|kapat|"
    r"weiter|los|fertig|speichern|später|suivant|continuer|commencer|terminer|plus tard|continuar|siguiente|empezar|guardar|más tarde|"
    r"avanti|inizia|continua|salva|più tardi|próximo|começar|salvar|mais tarde)\b",
    re.I,
)
# Ways out of a paywall or an offer sheet without buying.
ESCAPE = re.compile(r"^\s*(close|not now|maybe later|later|no thanks|skip|dismiss|kapat|şimdi değil|daha sonra|atla|vazgeç|später|schließen|plus tard|fermer|más tarde|cerrar|più tardi|chiudi|mais tarde|fechar)\b", re.I)
PAYWALL = re.compile(r"(restore purchases|restore|geri yükle|wiederherstellen|restaurer|restaurar|ripristina)", re.I)
# Never the main call-to-action of the first run: legal links, restore and buy buttons.
AVOID = re.compile(r"(restore|terms|privacy|policy|eula|geri yükle|koşul|gizlilik|datenschutz|bedingungen|conditions|confidentialité|términos|privacidad|termini|termos|privacidade|subscribe|abone ol|buy|satın al|purchase|kaufen|acheter|comprar|acquista)", re.I)
IAP_NOISE = re.compile(r"RN-IAP|service-disconnected|ServiceDisconnected|openiap|OpenIap|Play Store service is not connected|BillingClient|billing.*unavailable|E_SERVICE|E_IAP_NOT_AVAILABLE", re.I)
DIGITS = re.compile(r"\d+")
SCREEN = [1080, 2400]
T0 = time.time()


def left():
    return A.minutes * 60 - (time.time() - T0)


def sh(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return r.stdout
    except subprocess.TimeoutExpired:
        return ""


def adb(args, timeout=60):
    return sh(f"adb {args}", timeout=timeout)


def package_of(apk):
    tools = sorted(glob.glob(os.path.join(os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk"), "build-tools", "*", "aapt2")))
    if tools:
        out = sh(f'"{tools[-1]}" dump packagename "{apk}"').strip()
        if out:
            return out.splitlines()[0].strip()
    return None


def wait_boot():
    adb("wait-for-device", timeout=300)
    for _ in range(150):
        if adb("shell getprop sys.boot_completed").strip() == "1":
            return
        time.sleep(2)


def set_locale(loc):
    if not loc:
        return
    adb("root", timeout=60)
    time.sleep(3)
    wait_boot()
    adb(f'shell "setprop persist.sys.locale {loc}; setprop ctl.restart zygote"', timeout=60)
    time.sleep(8)
    wait_boot()
    time.sleep(10)


def dump():
    for _ in range(3):
        raw = adb("exec-out uiautomator dump /dev/tty", timeout=40)
        i = raw.find("<?xml")
        j = raw.rfind("</hierarchy>")
        if i > -1 and j > -1:
            try:
                return ET.fromstring(raw[i : j + len("</hierarchy>")])
            except ET.ParseError:
                pass
        time.sleep(1)
    return None


def bounds(n):
    m = re.findall(r"\d+", n.get("bounds", ""))
    if len(m) != 4:
        return None
    x1, y1, x2, y2 = map(int, m)
    return (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None


def nodes(root):
    return list(root.iter("node")) if root is not None else []


def top_package(root):
    for n in nodes(root):
        if n.get("package"):
            return n.get("package")
    return ""


def descriptor(n):
    return {"rid": n.get("resource-id", ""), "cls": n.get("class", "").split(".")[-1], "text": n.get("text", "")[:60], "desc": n.get("content-desc", "")[:60]}


def signature(root, pkg):
    items = sorted(
        {
            (n.get("resource-id", ""), n.get("class", "").split(".")[-1], DIGITS.sub("#", n.get("text", ""))[:40], DIGITS.sub("#", n.get("content-desc", ""))[:40])
            for n in nodes(root)
            if n.get("package") == pkg and (n.get("text") or n.get("content-desc") or n.get("resource-id") or n.get("clickable") == "true")
        }
    )
    return hashlib.sha1(json.dumps(items).encode()).hexdigest()[:12]


def has_content(root, pkg):
    return any((n.get("text") or n.get("content-desc")) for n in nodes(root) if n.get("package") == pkg)


def screen_text(root, pkg):
    return " ".join((n.get("text") or n.get("content-desc") or "") for n in nodes(root) if n.get("package") == pkg)


def is_paywall(root, pkg):
    return bool(PAYWALL.search(screen_text(root, pkg)))


def has_tabbar(root, pkg):
    # three or more small labelled buttons along the bottom edge
    row = []
    for n in nodes(root):
        b = bounds(n)
        if n.get("package") != pkg or n.get("clickable") != "true" or not b:
            continue
        if (b[1] + b[3]) / 2 > SCREEN[1] * 0.86 and (b[3] - b[1]) < SCREEN[1] * 0.12 and (b[2] - b[0]) < SCREEN[0] * 0.4:
            row.append(n)
    return len(row) >= 3


def label_of(n):
    d = descriptor(n)
    text = d["text"] or d["desc"]
    if not text:
        # React Native puts a button's label on a child Text, not on the clickable view itself
        for c in n.iter("node"):
            if c is not n and (c.get("text") or c.get("content-desc")):
                text = c.get("text") or c.get("content-desc")
                break
    return (text or d["rid"] or "").strip()[:60]


def candidates(root, pkg):
    out, seen = [], {}
    for n in nodes(root):
        if n.get("package") != pkg:
            continue
        b = bounds(n)
        if not b:
            continue
        cx, cy = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
        if not (0 <= cx < SCREEN[0] and 0 <= cy < SCREEN[1]):
            continue
        cls = n.get("class", "")
        if cls.endswith("EditText"):
            kind = "type"
        elif n.get("clickable") == "true" and n.get("enabled") == "true":
            kind = "tap"
        else:
            continue
        label = label_of(n)
        if DANGER.search(label):
            continue
        d = descriptor(n)
        key = json.dumps(d, sort_keys=True)
        seen[key] = seen.get(key, -1) + 1
        out.append({"kind": kind, "d": d, "nth": seen[key], "xy": [cx, cy], "label": label, "forward": bool(FORWARD.search(label)), "empty": not n.get("text"), "area": (b[2] - b[0]) * (b[3] - b[1]), "w": b[2] - b[0]})
    # forward buttons first, then fields, then the rest (keeps exploration moving instead of toggling chips)
    out.sort(key=lambda c: (0 if c["forward"] else 1 if c["kind"] == "type" else 2))
    return out


def pick_first_run(root, pkg, cands, tried, sig):
    taps = [c for c in cands if c["kind"] == "tap" and (sig, c["label"], c["nth"]) not in tried]
    if is_paywall(root, pkg):
        out = [c for c in taps if ESCAPE.search(c["label"])]
        return out[0] if out else None
    fwd = [c for c in taps if c["forward"] and not AVOID.search(c["label"])]
    if fwd:
        # the main button of a first-run page sits at the bottom
        return max(fwd, key=lambda c: c["xy"][1])
    cta = [c for c in taps if c["xy"][1] > SCREEN[1] * 0.55 and c["w"] > SCREEN[0] * 0.5 and not AVOID.search(c["label"])]
    if cta:
        return max(cta, key=lambda c: c["area"])
    # a question page whose Continue stays disabled until an answer is picked: pick the first answer
    opts = [c for c in taps if c["w"] > SCREEN[0] * 0.5 and not AVOID.search(c["label"])]
    return opts[0] if opts else None


def find(root, pkg, step):
    same = [n for n in nodes(root) if n.get("package") == pkg and descriptor(n) == step["d"] and bounds(n)]
    if len(same) > step["nth"]:
        b = bounds(same[step["nth"]])
        return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
    return tuple(step["xy"])


def tap(x, y):
    adb(f"shell input tap {x} {y}")


def scroll():
    adb(f"shell input swipe {SCREEN[0] // 2} {int(SCREEN[1] * 0.78)} {SCREEN[0] // 2} {int(SCREEN[1] * 0.3)} 350")


def type_into(c):
    hint = (c["d"]["text"] or "") + " " + (c["d"]["desc"] or "")
    value = "60" if re.search(r"\d", hint) or re.search(r"(volume|size|weight|age|amount|count|liter|litre|gal|kg|lb|cm|in\b|hacim|miktar)", hint, re.I) else "Test"
    adb(f'shell input text "{value}"')
    adb("shell input keyevent 111")


def alive(pkg):
    return bool(adb(f"shell pidof {pkg}").strip())


def launch(pkg):
    """Start the app fresh; on a busy emulator the process can take well over 4 s to appear, so wait for it."""
    adb(f"shell am force-stop {pkg}")
    adb(f"shell monkey -p {pkg} -c android.intent.category.LAUNCHER 1", timeout=30)
    for _ in range(12):
        time.sleep(2)
        if alive(pkg):
            time.sleep(2)
            return True
    return False


def open_route(pkg, route):
    url = f"{A.scheme}://{route.lstrip('/')}"
    adb(f'shell am start -W -a android.intent.action.VIEW -d "{url}" {pkg}', timeout=40)
    time.sleep(3)


def handle_foreign(root, pkg):
    tp = top_package(root)
    if tp == pkg or not tp:
        return False
    rids = {n.get("resource-id", ""): n for n in nodes(root)}
    # "System UI isn't responding" and similar ANR dialogs of the emulator itself: wait, never close
    for want in ("aerr_wait", "permission_allow_foreground_only_button", "permission_allow_button", "permission_allow_one_time_button", "button1", "aerr_close"):
        for rid, n in rids.items():
            if rid.endswith(want):
                b = bounds(n)
                if b:
                    tap((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
                    time.sleep(1.5)
                    return True
    adb("shell input keyevent 4")
    time.sleep(1)
    return True


def settle(pkg):
    """Wait until the screen stops changing AND shows something (a blank frame mid-transition is not a screen)."""
    last, root = None, None
    end = time.time() + 15
    while time.time() < end:
        time.sleep(0.8)
        root = dump()
        if root is None:
            continue
        guard = 0
        while root is not None and handle_foreign(root, pkg) and guard < 3:
            guard += 1
            root = dump()
        if root is None:
            continue
        sig = signature(root, pkg)
        blank = top_package(root) == pkg and not has_content(root, pkg)
        if sig == last and not blank:
            break
        last = sig
    return root


def death_report(pkg, n):
    """Why the app process is gone: Android's own exit record (crash, native crash, ANR, low memory, killed) plus the
    recent log at warning level, saved to crashes/<n>.txt before the log is cleared."""
    exit_info = adb(f"shell dumpsys activity exit-info {pkg}", timeout=60)
    reasons = re.findall(r"reason=(\d+)\s*\(([A-Z_]+)\)", exit_info)
    descs = re.findall(r"description=([^\n]*)", exit_info)
    log = adb("logcat -d -v brief -t 400 *:W", timeout=60)
    # Android keeps every crash's full stack in its own "crash" buffer: the message line is there even when the main
    # log has scrolled past it
    crash_buf = adb("logcat -d -v brief -b crash", timeout=60)
    os.makedirs(os.path.join(A.out, "crashes"), exist_ok=True)
    path = os.path.join("crashes", f"{n:02d}.txt")
    open(os.path.join(A.out, path), "w", encoding="utf-8").write("== logcat -b crash\n" + crash_buf[-30000:] + "\n\n== dumpsys activity exit-info\n" + exit_info[:20000] + "\n\n== logcat *:W (last 400)\n" + log)
    reason = f"{reasons[0][1]}" if reasons else "unknown"
    if descs and descs[0].strip() and descs[0].strip() != "null":
        reason += f": {descs[0].strip()[:200]}"
    # the exception line itself (e.g. "com.facebook.react.common.JavascriptException: TypeError: ...")
    msg = re.findall(r"(?:Exception|Error)[^\n]{0,20}: [^\n]{3,300}", crash_buf)
    if msg:
        reason += f" | {msg[-1].strip()[:300]}"
    return reason, path


def logcat_errors():
    out = adb("logcat -d -v brief *:E", timeout=60)
    lines = out.splitlines()
    # Java crashes (FATAL EXCEPTION / AndroidRuntime) and native ones (F/libc "Fatal signal", F/DEBUG tombstone lines)
    fatal = [l for l in lines if "FATAL EXCEPTION" in l or "AndroidRuntime" in l or "Fatal signal" in l or l.startswith(("F/libc", "F/DEBUG"))]
    # one console.error call spans several logcat lines: group them, then drop whole blocks that are the emulator's
    # missing Play Store (billing unavailable), so leftover "]" fragments do not count as errors
    blocks, cur = [], None
    for l in lines:
        m = re.match(r"^E/ReactNativeJS\(\s*(\d+)\): ?(.*)$", l)
        if not m:
            cur = None
            continue
        pid, text = m.groups()
        cont = cur is not None and cur[0] == pid and (not text.strip() or text[:1] in " \t]})" or text.startswith(("at ", "Caused by")))
        if cont:
            cur[1].append(text)
        else:
            cur = [pid, [text]]
            blocks.append(cur)
    texts = ["\n".join(b[1]) for b in blocks]
    js = [t[:1500] for t in texts if not IAP_NOISE.search(t)]
    iap = len(texts) - len(js)
    anr = [l for l in lines if " ANR " in l or "Application Not Responding" in l]
    return fatal, js, anr, iap, out


def main():
    wait_boot()
    size = re.findall(r"(\d+)x(\d+)", adb("shell wm size"))
    if size:
        SCREEN[0], SCREEN[1] = map(int, size[-1])
    set_locale(A.locale)
    pkg = package_of(A.apk)
    r = sh(f'adb install -r -g "{A.apk}"', timeout=600)
    if "Success" not in r and not pkg:
        print("install failed", r[:500])
        sys.exit(2)
    if not pkg:
        pkg = adb("shell pm list packages -3").split()[-1].replace("package:", "")
    adb("logcat -c")
    # the emulator has just booted and is still busy (dexopt, system UI): give it a moment before the first launch
    time.sleep(15)
    if not launch(pkg) and not launch(pkg):
        fatal, js, anr, iap, full = logcat_errors()
        open(os.path.join(A.out, "logcat-errors.txt"), "w", encoding="utf-8").write(full)
        verdict = "crashed" if fatal else "did not start (no crash in the log: emulator too slow?)"
        json.dump({"package": pkg, "launch": verdict, "fatal": fatal[:80], "js": js[:80]}, open(os.path.join(A.out, "report.json"), "w"), indent=1)
        print("app did not start:", verdict)
        return
    states, queue, actions, crashes, routes_seen = {}, [], [], [], {}

    def record(root, path, origin, explore=True):
        sig = signature(root, pkg)
        if sig in states:
            if explore and not states[sig]["explore"]:
                # first seen during the first run, now reachable again: explore it from here
                states[sig].update({"path": path, "origin": origin, "explore": True})
                queue.append(sig)
            return sig, False
        idx = len(states) + 1
        shot = os.path.join("screens", f"{idx:03d}-{sig}.png")
        sh(f'adb exec-out screencap -p > "{os.path.join(A.out, shot)}"', timeout=60)
        open(os.path.join(A.out, "screens", f"{idx:03d}-{sig}.xml"), "w", encoding="utf-8").write(ET.tostring(root, encoding="unicode"))
        texts = [n.get("text") for n in nodes(root) if n.get("package") == pkg and n.get("text")][:12]
        states[sig] = {"id": idx, "screenshot": shot, "path": path, "origin": origin, "texts": texts, "explore": explore}
        if explore:
            queue.append(sig)
        return sig, True

    def run_step(root, step):
        if step["kind"] == "deeplink":
            open_route(pkg, step["route"])
        elif step["kind"] == "scroll":
            scroll()
        else:
            x, y = find(root, pkg, step) if root is not None else tuple(step["xy"])
            tap(x, y)
            if step["kind"] == "type":
                type_into(step)

    def replay(path):
        if path and path[0]["kind"] == "deeplink":
            adb(f"shell am force-stop {pkg}")
            root = None
        else:
            launch(pkg)
            root = settle(pkg)
        for step in path:
            run_step(root, step)
            root = settle(pkg)
            if not alive(pkg):
                return None
        return root

    # ---- Phase A: first-run flow, to the end ---------------------------------------------------------------------------
    # Screens seen here are recorded (screenshots) but not explored later: after the first run the app no longer shows
    # them, so their tap paths cannot be replayed.
    root = settle(pkg)
    if root is not None:
        record(root, [], "launch", explore=False)
    tried_a, backs = set(), 0
    for _ in range(30):
        if root is None or left() < 90 or not alive(pkg):
            break
        if top_package(root) == pkg and has_tabbar(root, pkg) and not is_paywall(root, pkg):
            break
        sig = signature(root, pkg)
        for c in [c for c in candidates(root, pkg) if c["kind"] == "type" and c["empty"]][:4]:
            tap(*c["xy"])
            type_into(c)
        after_fill = settle(pkg)
        root = after_fill if after_fill is not None else root
        # a slow emulator can sit on a blank transition frame for longer than one settle: wait, never press Back on it
        for _ in range(3):
            if top_package(root) != pkg or has_content(root, pkg):
                break
            again = settle(pkg)
            root = again if again is not None else root
        if top_package(root) == pkg and not has_content(root, pkg):
            actions.append({"from": "first run", "action": "wait", "label": "(blank screen)", "result": "still blank after ~60 s (see blank-first-run.txt)"})
            # evidence for a person: the real view tree (alpha, visibility, overlays) and what the screen shows
            open(os.path.join(A.out, "blank-first-run.txt"), "w", encoding="utf-8").write(adb("shell dumpsys activity top", timeout=60)[:400000])
            sh(f'adb exec-out screencap -p > "{os.path.join(A.out, "blank-first-run.png")}"', timeout=60)
            break
        sig = signature(root, pkg)
        c = pick_first_run(root, pkg, candidates(root, pkg), tried_a, sig)
        if c is None:
            # a paywall or sheet with no labelled way out: Back closes it
            if backs < 3:
                backs += 1
                adb("shell input keyevent 4")
                actions.append({"from": "first run", "action": "back", "label": "(back)", "result": ""})
                root = settle(pkg)
                if root is not None and top_package(root) == pkg:
                    s2, new = record(root, [], "first run", explore=False)
                    actions[-1]["result"] = f"screen {states[s2]['id']}{' (new)' if new else ''}"
                    continue
            break
        tried_a.add((sig, c["label"], c["nth"]))
        tap(*c["xy"])
        actions.append({"from": "first run", "action": "tap", "label": c["label"], "result": ""})
        root = settle(pkg)
        if not alive(pkg):
            fatal, js, anr, iap, _ = logcat_errors()
            reason, log = death_report(pkg, len(crashes) + 1)
            crashes.append({"from": "first run", "path": [a["label"] for a in actions if a["from"] == "first run"], "reason": reason, "log": log, "fatal": (fatal[:15] + ["..."] + fatal[-25:]) if len(fatal) > 40 else fatal, "js": js[-20:]})
            actions[-1]["result"] = "CRASH"
            adb("logcat -c")
            break
        if root is None:
            break
        if top_package(root) == pkg:
            s2, new = record(root, [], "first run", explore=False)
            actions[-1]["result"] = f"screen {states[s2]['id']}{' (new)' if new else ''}"

    # The home screen as a plain launch shows it from now on: Phase C starts here.
    root = replay([])
    if root is not None and top_package(root) == pkg:
        record(root, [], "home (launch after first run)")

    # ---- Phase B: every route by deep link ------------------------------------------------------------------------------
    routes = []
    if A.routes and A.scheme and os.path.exists(A.routes):
        routes = [r.strip() for r in open(A.routes, encoding="utf-8") if r.strip()]
    for route in routes:
        if left() < 120:
            break
        step = {"kind": "deeplink", "route": route, "label": f"open {route}", "d": {}, "nth": 0, "xy": [0, 0]}
        open_route(pkg, route)
        root = settle(pkg)
        if not alive(pkg):
            fatal, js, anr, iap, _ = logcat_errors()
            reason, log = death_report(pkg, len(crashes) + 1)
            crashes.append({"from": "deeplink", "path": [route], "reason": reason, "log": log, "fatal": (fatal[:15] + ["..."] + fatal[-25:]) if len(fatal) > 40 else fatal, "js": js[-20:]})
            routes_seen[route] = "CRASH"
            adb("logcat -c")
            launch(pkg)
            continue
        if root is not None and top_package(root) == pkg:
            sig, new = record(root, [step], f"route {route}")
            routes_seen[route] = f"screen {states[sig]['id']}"
        else:
            routes_seen[route] = "not shown"

    # ---- Phase C: tap everything on every screen ------------------------------------------------------------------------
    tried = set()
    while queue and left() > 30 and len(actions) < A.max_actions:
        sig = queue.pop(0)
        st = states[sig]
        root = replay(st["path"])
        if root is None or signature(root, pkg) != sig:
            continue
        cands = candidates(root, pkg) + [{"kind": "scroll", "d": {}, "nth": 0, "xy": [0, 0], "label": "(scroll)", "forward": False, "empty": False}]
        for c in cands:
            if left() < 30 or len(actions) >= A.max_actions:
                break
            key = (sig, json.dumps(c["d"], sort_keys=True), c["nth"], c["kind"])
            if key in tried:
                continue
            tried.add(key)
            run_step(root, c)
            after = settle(pkg)
            entry = {"from": st["id"], "action": c["kind"], "label": c["label"]}
            if not alive(pkg):
                fatal, js, anr, iap, _ = logcat_errors()
                reason, log = death_report(pkg, len(crashes) + 1)
                crashes.append({"from": st["id"], "path": [s.get("label") for s in st["path"]] + [c["label"]], "reason": reason, "log": log, "fatal": (fatal[:15] + ["..."] + fatal[-25:]) if len(fatal) > 40 else fatal, "js": js[-20:]})
                entry["result"] = "CRASH"
                actions.append(entry)
                adb("logcat -c")
                root = replay(st["path"])
                if root is None or signature(root, pkg) != sig:
                    break
                continue
            if after is None:
                entry["result"] = "no-dump"
                actions.append(entry)
                continue
            if top_package(after) != pkg:
                entry["result"] = f"left app: {top_package(after)}"
                actions.append(entry)
                adb("shell input keyevent 4")
                after = settle(pkg)
            if after is not None and top_package(after) == pkg:
                new_sig, is_new = record(after, st["path"] + [c], f"from screen {st['id']}")
                entry["result"] = f"screen {states[new_sig]['id']}{' (new)' if is_new else ''}"
            else:
                new_sig = None
                entry.setdefault("result", "outside app")
            actions.append(entry)
            if new_sig != sig:
                adb("shell input keyevent 4")
                back = settle(pkg)
                if back is None or top_package(back) != pkg or signature(back, pkg) != sig:
                    root = replay(st["path"])
                    if root is None or signature(root, pkg) != sig:
                        break
                else:
                    root = back
            else:
                root = after
    fatal, js, anr, iap, full = logcat_errors()
    open(os.path.join(A.out, "logcat-errors.txt"), "w", encoding="utf-8").write(full)
    report = {
        "package": pkg,
        "locale": A.locale or "default",
        "routes": routes_seen,
        "screens": [{**{k: v for k, v in s.items() if k != "explore"}, "path": [p.get("label") for p in s["path"]]} for s in sorted(states.values(), key=lambda s: s["id"])],
        "actions": actions,
        "crashes": crashes,
        "jsErrors": js[-60:],
        "iapUnavailableBlocks": iap,
        "anr": anr[-20:],
        "stats": {"screens": len(states), "actions": len(actions), "crashes": len(crashes), "jsErrors": len(js), "routes": len(routes), "routesShown": sum(1 for v in routes_seen.values() if v.startswith("screen")), "leftApp": sum(1 for a in actions if str(a.get("result", "")).startswith("left app"))},
    }
    json.dump(report, open(os.path.join(A.out, "report.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps(report["stats"]))


if __name__ == "__main__":
    main()
