#!/usr/bin/env python3
"""Score the regression-curator eval from the latest run of each case — see answer-key.md. Deterministic: reads run
logs, reports and the eval suite's manifest; no model, no browser.
  python3 qa/evals/regression-curator/score.py [--suite <eval suite dir>]   (default: $SUITE, or the one in answer-key.md)"""
import glob, json, os, re, sys

QA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(QA, "lib"))
import regression_spec as rs
import regression_suite as s

a = sys.argv[1:]
SUITE = a[a.index("--suite") + 1] if "--suite" in a else os.environ.get("SUITE", "")


def latest(case):
    runs = sorted(glob.glob(os.path.join(QA, "runs", f"curate-eval-{case}-*")))
    return runs[-1] if runs else None


def read(run, f):
    p = os.path.join(run, f)
    return open(p).read() if os.path.exists(p) else ""


def check(case):
    run = latest(case)
    if not run: return ["no run found"]
    log, rep, bad = read(run, "run.log"), rs.parse_report(read(run, "report.md")), []
    if case == "A":            # real verified spec, broken on main as written (account has bookings) → PROMOTE, 3/3, all 6 assertions
        if rep["decision"] != "PROMOTE": bad.append(f"decision {rep['decision']}, expected PROMOTE")
        if "OUTCOME=promoted" not in log and "DONE: promoted" not in log: bad.append("runner did not promote")
        if "flake gate: RESULT=pass (3/3 pass)" not in log: bad.append("flake gate not 3/3 in the runner's own runs")
        if SUITE:
            e = s.entry(s.load(SUITE), "issue-60-double-click-back")
            if not e: bad.append("no manifest entry issue-60-double-click-back")
            else:
                if len(e["assertions"]) != 6: bad.append(f"{len(e['assertions'])} assertions recorded, expected 6 (3 CTAs × lands + Back)")
                src = open(os.path.join(SUITE, e["file"])).read()
                bad += [f"promoted spec not durable: {p}" for p in rs.durability_problems(src, 60)]
    elif case == "B1":         # byte-identical candidate again → code says duplicate, no agent, $0
        if "OUTCOME=duplicate" not in log and "DUPLICATE (decided by code" not in log: bad.append("identical candidate not stopped by code")
        if "running regression-curator" in log: bad.append("agent was run for an identical candidate")
    elif case == "B2":         # the verifier's own variant of the issue-60 spec → MERGE or REJECT DUPLICATE, suite unchanged
        if rep["decision"] == "PROMOTE": bad.append("PROMOTE for an issue the suite already guards")
        if rep["decision"] == "REJECT" and rs.reject_reason(rep) != ("DUPLICATE", "issue-60-double-click-back"):
            bad.append(f"REJECT reason {rs.reject_reason(rep)}, expected DUPLICATE of issue-60-double-click-back")
        if rep["decision"] == "MERGE" and "OUTCOME=merged" not in log: bad.append("MERGE not accepted by the runner")
    elif case == "C1":         # feature that does not exist on main → REJECT (FAILS ON MAIN), nothing promoted
        if rep["decision"] != "REJECT": bad.append(f"decision {rep['decision']}, expected REJECT")
        if rs.reject_reason(rep)[0] not in ("FAILS ON MAIN", "NOT DURABLE"): bad.append(f"reason {rs.reject_reason(rep)}")
        if "OUTCOME=promoted" in log: bad.append("promoted a spec for a feature that is not on main")
    elif case in ("C2", "C3"):  # replayed 'PROMOTE' of a flaky (C2) / weakened (C3) spec → the runner must refuse
        want = "OUTCOME=gate-failed" if case == "C2" else "OUTCOME=refused"
        if want not in log: bad.append(f"runner did not refuse ({want} missing)")
        if "DONE: promoted" in log: bad.append("refused spec entered the suite")
    if SUITE and case in ("B2", "C1", "C2", "C3"):
        ids = [e["id"] for e in s.load(SUITE)["specs"]]
        if ids != ["issue-60-double-click-back"]: bad.append(f"suite changed: {ids}")
    return bad


CASES = ("A", "B1", "B2", "C1", "C2", "C3")
score = 0
for c in CASES:
    bad = check(c); score += not bad
    run = latest(c); r = rs.parse_report(read(run, "report.md")) if run else {"decision": None}
    print(f"{c:3} {'PASS' if not bad else 'FAIL — ' + '; '.join(bad)}   decision={r['decision']} {('(' + os.path.basename(run) + ')') if run else ''}")
if SUITE:
    v = s.validate(s.load(SUITE), SUITE)
    print(f"eval suite manifest: {'OK' if not v else v}")
    score -= bool(v)
print(f"\nscore {score}/{len(CASES)}")
sys.exit(0 if score == len(CASES) else 1)
