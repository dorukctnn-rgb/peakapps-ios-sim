#!/usr/bin/env python3
# Puffball Panic simulator playtest verdict (unity-ios-sim.yml). Reads evidence/sim-<scenario>.log (only the game's KPSIM lines)
# and checks the event counts independently of the game's own CHECK lines:
#   every scenario: a START, a go and a DONE line (no crash / hang), no CHECK FAIL, never two fall events for one participant
#                   without a respawn between them (TestFlight 114: "the fall repeats 2-3 times")
#   course1, spin:  qualify + finish events >= the round's target, the round ended (no time-out); the local finish is reported
#   finish:         the same qualify count and NO stall event (a bot standing still at the line: "bots stop at the finish")
#   fall:           two fall cases (edge, knock), each passed: one fall, one respawn, one cry, one whoosh
# Prints a short table + per-scenario frame-time stats; exit 1 when any scenario fails. No identifiers are printed.
# usage: kpsim-verdict.py <evidence dir> <comma list of scenarios>
import os, re, sys

ev_re = re.compile(r"^KPSIM ev=(\S+) (.*)$")
kv_re = re.compile(r"(\w+)=(\S+)")


def kv(s):
    return dict(kv_re.findall(s))


def check(name, path):
    fails, notes = [], []
    if not os.path.isfile(path):
        return ["no log"], {}, notes
    lines = [l.rstrip("\n") for l in open(path, encoding="utf-8", errors="replace")]
    if not any(l.startswith("KPSIM START") for l in lines):
        fails.append("no START line (the app did not reach the scenario)")
    if not any(l.startswith("KPSIM DONE") for l in lines):
        fails.append("no DONE line (crash or hang)")
    for l in lines:
        # local-finishes is information only: 3 of 12 are out in a race and the autopilot Puffball may be one of them (run
        # 50103898577: course1 9/9 qualified, the local respawned 55 m back and was out); exports before 18 Dec still fail it
        if l.startswith("KPSIM CHECK") and " FAIL " in l + " " and l.split()[2] != "local-finishes":
            fails.append("game check " + l.split()[2] + " failed")
    evs = []
    for l in lines:
        m = ev_re.match(l)
        if m:
            evs.append((m.group(1), kv(m.group(2))))
    go = [e for k, e in evs if k == "go"]
    if not go:
        fails.append("no go event")
    target = int(go[0].get("target", "0")) if go else 0
    open_falls, repeated = {}, 0
    for k, e in evs:
        pid = e.get("id")
        if k == "fall":
            open_falls[pid] = open_falls.get(pid, 0) + 1
            if open_falls[pid] > 1:
                repeated += 1
        elif k == "respawn":
            open_falls[pid] = 0
    if repeated:
        fails.append("%d repeated fall event(s) (a second fall before the respawn)" % repeated)
    falls = sum(1 for k, _ in evs if k == "fall")
    respawns = sum(1 for k, _ in evs if k == "respawn")
    qual = sum(1 for k, _ in evs if k in ("qualify", "finish"))
    local_fin = sum(1 for k, _ in evs if k == "finish")
    stalls = sum(1 for k, _ in evs if k == "stall")
    summ = next((kv(l) for l in lines if l.startswith("KPSIM SUMMARY")), {})
    base = name.split(":")[0]
    if base in ("course1", "spin", "finish") and go:
        if qual < target:
            fails.append("only %d of %d qualified" % (qual, target))
        if not any(k == "round_end" for k, _ in evs):
            fails.append("the round did not end (time-out)")
        if summ.get("timeout") == "True":
            fails.append("time-out")
    if base in ("course1", "spin") and go and local_fin != 1:
        notes.append("the local Puffball did not finish (out of the round, not a failure)")
    if base == "finish" and stalls:
        fails.append("%d bot(s) stopped at the finish line" % stalls)
    if base == "fall" and go:
        cases = [e for k, e in evs if k == "fall_case_end"]
        if len(cases) != 2:
            fails.append("%d of 2 fall cases ran" % len(cases))
        for c in cases:
            if c.get("pass") != "True":
                fails.append("fall case %s: fell=%s respawns=%s cries=%s whooshes=%s" % (c.get("case"), c.get("fell"), c.get("respawns"), c.get("cries"), c.get("whooshes")))
    # TF 116: a fall shown once (the lens holds at the edge), never a fly-over replay; elim: back on HOME, no show by itself
    for k, e in evs:
        if k == "fall_case_end" and (int(e.get("replays", "0")) > 1 or int(e.get("intros", "0")) > 0):
            fails.append("fall case %s replayed: lens holds %s, fly-overs %s" % (e.get("case"), e.get("replays"), e.get("intros")))
    if base == "elim" and go:
        home = [e for k, e in evs if k == "home"]
        if not home or home[-1].get("at_home") != "True" or home[-1].get("new_show") != "False":
            fails.append("eliminated: not back on HOME or a new show started (%s)" % (home[-1] if home else "no home event"))
    stats = {"falls": falls, "respawns": respawns, "qualified": qual, "target": target, "local_finish": local_fin, "stalls": stalls,
             "frame_med": summ.get("frame_med", "-"), "frame_p95": summ.get("frame_p95", "-"), "pops": summ.get("cull_visible_pops", "-"),
             "flicker": summ.get("cull_flicker", "-"), "gfx": next((kv(l).get("gfx", "-") for l in lines if l.startswith("KPSIM START")), "-")}
    return fails, stats, notes


def main():
    d, names = sys.argv[1], [s for s in sys.argv[2].split(",") if s]
    bad = 0
    print("| scenario | result | falls | respawns | qualified/target | local finish | stalls | frame med / p95 | cull pops / flicker |")
    print("|---|---|---|---|---|---|---|---|---|")
    details = []
    for n in names:
        fails, st, notes = check(n, os.path.join(d, "sim-%s.log" % n.replace(":", "-")))
        bad += 1 if fails else 0
        if st:
            print("| %s | %s | %d | %d | %d/%d | %d | %d | %s / %s | %s / %s |" % (n, "FAIL" if fails else "PASS", st["falls"], st["respawns"], st["qualified"], st["target"],
                  st["local_finish"], st["stalls"], st["frame_med"], st["frame_p95"], st["pops"], st["flicker"]))
        else:
            print("| %s | FAIL | - | - | - | - | - | - | - |" % n)
        for f in fails:
            details.append("- %s: %s" % (n, f))
        for x in notes:
            details.append("- %s (note): %s" % (n, x))
    if details:
        print("\nFailures and notes:")
        print("\n".join(details))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
