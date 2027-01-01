#!/usr/bin/env python3
"""List an Expo Router app's static routes and its URL scheme, for the emulator crawler.

  python3 routes.py apps/guppi out/guppi      -> out/guppi/routes.txt (one route per line, "/" first) and scheme.txt
Skips layouts, +not-found/+html, private (_x) files, tests, and dynamic segments ([id]) that need real data.
"""
import os
import re
import shutil
import sys

app_dir, out_dir = sys.argv[1], sys.argv[2]
os.makedirs(out_dir, exist_ok=True)
root = next((os.path.join(app_dir, c) for c in ("src/app", "app") if os.path.isdir(os.path.join(app_dir, c))), None)
routes = set()
if root:
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("__tests__", "__mocks__", "components")]
        rel = os.path.relpath(dirpath, root).replace("\\", "/")
        segs = [] if rel == "." else rel.split("/")
        if any(s.startswith(("[", "+", "_")) for s in segs):
            continue
        segs = [s for s in segs if not (s.startswith("(") and s.endswith(")"))]
        for f in files:
            name, ext = os.path.splitext(f)
            if ext not in (".tsx", ".ts", ".jsx", ".js"):
                continue
            for suffix in (".android", ".ios", ".native", ".web"):
                if name.endswith(suffix):
                    name = name[: -len(suffix)]
            if name.startswith(("_", "+", "[")) or name.endswith((".test", ".spec")):
                continue
            path = "/".join(segs if name == "index" else segs + [name])
            routes.add("/" + path if path else "/")
ordered = sorted(routes, key=lambda r: (r != "/", r.count("/"), r))
open(os.path.join(out_dir, "routes.txt"), "w", encoding="utf-8").write("\n".join(ordered) + "\n")

scheme = ""
for cfg in ("app.config.ts", "app.config.js", "app.json"):
    p = os.path.join(app_dir, cfg)
    if os.path.exists(p):
        m = re.search(r"scheme['\"]?\s*:\s*\[?\s*['\"]([A-Za-z0-9.+-]+)['\"]", open(p, encoding="utf-8").read())
        if m:
            scheme = m.group(1)
            break
open(os.path.join(out_dir, "scheme.txt"), "w", encoding="utf-8").write(scheme)
# optional scripted check the app repo brings along (scenario.py)
for name in ("lock-scenario.json", "notify-scenario.json", "pick-scenario.json", "upgrade-old.json", "upgrade-new.json"):
    steps = os.path.join(app_dir, "store", "play", name)
    if os.path.exists(steps):
        open(os.path.join(out_dir, name), "w", encoding="utf-8").write(open(steps, encoding="utf-8").read())
files = os.path.join(app_dir, "store", "play", "test-files")
if os.path.isdir(files):
    shutil.copytree(files, os.path.join(out_dir, "test-files"), dirs_exist_ok=True)
print(f"{len(ordered)} routes, scheme '{scheme}': {', '.join(ordered[:30])}")
