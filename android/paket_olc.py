#!/usr/bin/env python3
"""Numbers Google Play's "DEX code optimization" vital looks at, read from an AAB (and, for comparison, from an APK).

  python3 paket_olc.py app.aab before.apk out.json
- uncompressed DEX bytes of the AAB (Play's floor for the rule: 10 MB) and of the unshrunk APK,
- R8's own statistics from BUNDLE-METADATA/**/r8.json (shrinking, optimization, obfuscation percent; Play wants 25 or more),
- obfuscation as the mapping file shows it (the fallback Play uses when r8.json of that R8 version is not trusted).
Prints one summary line per number (no names of the app). Standard library only.
"""
import json
import re
import sys
import zipfile


def dex_bytes(path):
    with zipfile.ZipFile(path) as z:
        return sum(i.file_size for i in z.infolist() if i.filename.endswith(".dex"))


def main(aab, before, out):
    r = {"dexAfter": dex_bytes(aab)}
    if before != "-":
        r["dexBefore"] = dex_bytes(before)
        r["dexSmallerPercent"] = round(100 * (1 - r["dexAfter"] / r["dexBefore"]), 1)
    with zipfile.ZipFile(aab) as z:
        names = z.namelist()
        meta = [n for n in names if n.startswith("BUNDLE-METADATA/")]
        r["bundleMetadata"] = meta
        r8 = next((n for n in meta if n.endswith("r8.json")), None)
        if r8:
            j = json.loads(z.read(r8))
            r["r8"] = j
            s = j.get("stats") or {}
            r["score"] = {k: round(100 - s[v], 1) for k, v in (("shrinking", "noShrinkingPercentage"), ("optimization", "noOptimizationPercentage"), ("obfuscation", "noObfuscationPercentage")) if isinstance(s.get(v), (int, float))}
        mp = next((n for n in meta if n.endswith("proguard.map")), None)
        r["mapping"] = bool(mp)
        if mp:
            total = renamed = 0
            for line in z.read(mp).decode("utf-8", "replace").splitlines():
                m = re.match(r"^(\S+) -> (\S+):$", line)
                if m:
                    total += 1
                    renamed += m.group(1) != m.group(2)
            r["mappingClasses"], r["mappingRenamedPercent"] = total, round(100 * renamed / max(total, 1), 1)
        r["abis"] = sorted({n.split("/")[2] for n in names if re.match(r"^base/lib/[^/]+/", n)})
    json.dump(r, open(out, "w"), indent=1)
    mb = lambda b: f"{b / 1048576:.1f} MB"  # noqa: E731
    print("DEX after", mb(r["dexAfter"]), "before", mb(r["dexBefore"]) if "dexBefore" in r else "n/a", "smaller %", r.get("dexSmallerPercent"))
    print("r8.json score", r.get("score", "none"), "compiler", (r.get("r8") or {}).get("version"))
    print("mapping in bundle", r["mapping"], "classes renamed %", r.get("mappingRenamedPercent"), "abis", ",".join(r["abis"]))


main(*sys.argv[1:4])
