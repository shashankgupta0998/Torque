"""Rule tests for the regression suite (manifest, discovery, flake, quarantine, promotion) —
run: python3 qa/lib/test_regression_suite.py  (no browser, no GitHub, no agents, $0)"""
import json, os, tempfile
import regression_curate as rc
import regression_spec as rs
import regression_suite as s
from test_regression_spec import DURABLE, REAL, REPORT

AT = "2026-10-02T12:00"
NAMES = ["Add Vehicle lands on /customer/vehicles", "one Back after double-clicking Add Vehicle returns to the dashboard"]

def tmp(): return tempfile.mkdtemp(prefix="regression-curator-test-")

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text if isinstance(text, str) else json.dumps(text)); return path

def suite_with_one(status="active"):
    d = tmp(); m = s.empty()
    write(os.path.join(d, "specs", "issue-60-double-click-back.cjs"), DURABLE)
    e = s.make_entry("issue-60-double-click-back", "One Back after a double-click returns to the dashboard", DURABLE,
                     {"candidate": "t", "pr": 62, "issue": 60, "spec_sha256": rs.sha(REAL)}, NAMES, AT, ["pass"] * 3, "curate-t")
    m["specs"].append(e)
    if status == "quarantined": s.quarantine(m, e["id"], "flaky", AT)
    s.save(d, m)
    return d, m

def result(path, statuses, names=NAMES, expected=None):
    runs = [{"status": st, "assertions": [{"name": n, "pass": st == "pass", "expected": (expected or {}).get(n)} for n in names]} for st in statuses]
    return write(path, {"runs": runs})

# ---------- manifest ----------
def test_manifest_roundtrip_and_validation():
    d, m = suite_with_one()
    assert s.validate(s.load(d), d) == [] and s.load(tmp()) == s.empty(), "a missing manifest is an empty suite"
    assert m["specs"][0]["routes"] == ["/customer/dashboard", "/customer/vehicles"] and m["specs"][0]["account"] == "customer"
    write(os.path.join(d, "specs", "stray.cjs"), DURABLE)
    assert "orphan" in s.validate(m, d)[0], "a spec file nobody registered"
    os.remove(os.path.join(d, "specs", "stray.cjs")); os.remove(os.path.join(d, "specs", "issue-60-double-click-back.cjs"))
    assert "does not exist" in s.validate(m, d)[0], "an entry whose file is gone"

def test_incomplete_entries_are_caught():
    d, m = suite_with_one()
    e = m["specs"][0]
    for k, v, want in (("proves", " ", "'proves' is empty"), ("routes", [], "no routes"), ("assertions", [], "no assertions"),
                       ("account", "root", "unknown"), ("status", "deleted", "status must be"), ("sources", [{"pr": 1}], "spec_sha256")):
        old = e[k]; e[k] = v
        assert any(want in b for b in s.validate(m, d)), (k, s.validate(m, d))
        e[k] = old
    del e["flakes"]
    assert "missing field 'flakes'" in s.validate(m, d)[0]

def test_new_id_is_deterministic():
    assert s.new_id(60, "qa/browser/specs/issue-60-double-click-back.cjs") == "issue-60-double-click-back"
    assert s.new_id(57, "Fix customer bookings list calling non-existent GET /bookings") == "issue-57-fix-customer-bookings-list-calling"
    assert s.new_id(60, "issue-60-double-click-back.cjs", taken=["issue-60-double-click-back"]) == "issue-60-double-click-back-2"
    assert s.new_id(None, "spec.cjs") == "spec-spec"

# ---------- flake decision ----------
def test_classify():
    assert s.classify(["pass"] * 3) == "stable"
    assert s.classify(["pass", "fail", "pass"]) == "flaky" and s.classify(["broken", "pass", "pass"]) == "flaky"
    assert s.classify(["fail"] * 3) == "failing" and s.classify(["fail", "broken", "fail"]) == "failing", "never passed → not a flake"
    assert s.classify(["broken"] * 3) == "broken" and s.classify([]) == "broken"

def test_gate_needs_three_of_three():
    assert s.gate(["pass"] * 3) == (True, "3/3 stable")
    assert s.gate(["pass", "pass"])[0] is False, "two runs are not enough, even if both pass"
    assert s.gate(["pass", "fail", "pass"]) == (False, "2/3 flaky") and s.gate([]) == (False, "0/0 broken")

def test_rerun_only_when_not_green():
    assert s.needs_rerun(["pass"]) == 0 and s.needs_rerun(["fail"]) == 2 and s.needs_rerun(["broken", "pass"]) == 1 and s.needs_rerun(["fail"] * 3) == 0

# ---------- suite runs + quarantine ----------
def test_record_pass_fail_and_history():
    d, m = suite_with_one(); sid = "issue-60-double-click-back"
    assert s.record(m, sid, ["pass"], NAMES, AT, "regression-1") == "pass" and s.entry(m, sid)["status"] == "active"
    assert s.record(m, sid, ["fail"] * 3, NAMES, AT, "regression-2") == "fail"
    e = s.entry(m, sid)
    assert e["status"] == "active", "a real failure is NOT quarantined — it must stay red"
    assert e["last_result"] == {"at": AT, "result": "fail", "runs": ["fail"] * 3, "run": "regression-2"}
    assert [h["result"] for h in e["history"]] == ["pass", "pass", "fail"]
    assert s.record(m, sid, ["broken"] * 3, [], AT, "r3") == "broken" and s.suite_exit({sid: "broken"}) == 1
    for _ in range(30): s.record(m, sid, ["pass"], NAMES, AT, "r")
    assert len(e["history"]) == s.HISTORY

def test_flaky_spec_is_quarantined_never_deleted():
    d, m = suite_with_one(); sid = "issue-60-double-click-back"
    assert s.record(m, sid, ["fail", "pass", "pass"], NAMES, AT, "regression-9") == "flaky"
    e = s.entry(m, sid)
    assert e["status"] == "quarantined" and e["flakes"] == 1 and "fail pass pass" in e["quarantine"]["reason"] and e["quarantine"]["run"] == "regression-9"
    s.save(d, m)
    assert os.path.exists(os.path.join(d, e["file"])) and s.validate(s.load(d), d) == [], "entry and file stay"
    assert s.active(m) == [], "quarantined specs are not run"
    assert s.suite_exit({sid: "flaky"}) == 3 and s.suite_exit({sid: "flaky", "x": "fail"}) == 1 and s.suite_exit({sid: "pass"}) == 0 and s.suite_exit({}) == 0
    s.unquarantine(m, sid)
    assert s.active(m) == [e] and e["quarantine"] is None and e["flakes"] == 1, "history of the flake is kept"

def test_passing_spec_that_lost_an_assertion_is_a_failure():
    d, m = suite_with_one(); sid = "issue-60-double-click-back"
    assert s.record(m, sid, ["pass"], NAMES[:1], AT, "r") == "weakened"
    assert s.entry(m, sid)["last_result"]["missing_assertions"] == NAMES[1:] and s.suite_exit({sid: "weakened"}) == 1

def test_harness_result_reading():
    d = tmp()
    st, every, run1 = s.harness_runs(result(os.path.join(d, "r.json"), ["pass", "fail", "pass"]))
    assert st == ["pass", "fail", "pass"] and every == set(NAMES) and run1[0]["name"] == NAMES[0]
    write(os.path.join(d, "b.json"), {"runs": [{"status": "pass", "assertions": [{"name": "a"}, {"name": "b"}]}, {"status": "broken", "assertions": [{"name": "a"}]}]})
    assert s.harness_runs(os.path.join(d, "b.json"))[1] == {"a"}, "only assertions made in EVERY run count"
    assert s.harness_runs(os.path.join(d, "missing.json")) == ([], set(), [])

# ---------- discovery ----------
def verify_run(runs, name, proof="VERIFIED", verdict="VERIFIED", spec=REAL, issue=60):
    d = os.path.join(runs, name)
    write(os.path.join(d, "proof.json"), {"proof": proof, "why": ""})
    write(os.path.join(d, "report.md"), f"## 🌐 Browser verification — PR\n\n**Verdict: {verdict}** — x\n")
    write(os.path.join(d, "pr.json"), {"body": f"## Fixes #{issue}\n", "headRefName": "fix/x"})
    if spec: write(os.path.join(d, "spec.cjs"), spec)
    return d

def test_discovery():
    runs = tmp(); merged = lambda pr: {62: "MERGED", 66: "MERGED", 67: "OPEN", 70: "MERGED", 80: "MERGED", 81: "MERGED"}.get(pr)
    verify_run(runs, "verify-62-2026-10-01T1807", proof="NOT FIXED", verdict="NOT FIXED")
    verify_run(runs, "verify-62-2026-10-02T1237")                                           # the later run wins
    verify_run(runs, "verify-66-2026-10-02T1041", spec=DURABLE, issue=57)                    # promoted before (see suite below)
    verify_run(runs, "verify-67-2026-10-02T1050", spec=REAL + "//67\n", issue=58)            # PR still open
    verify_run(runs, "verify-70-2026-10-02T1100", spec=REAL + "//70\n")
    verify_run(runs, "verify-70-2026-10-02T1200", proof="NEEDS HUMAN", verdict="NEEDS HUMAN") # latest run is not VERIFIED
    verify_run(runs, "verify-80-2026-10-02T1300", verdict="REGRESSION", spec=REAL + "//80\n") # agent downgraded the proof
    verify_run(runs, "verify-81-2026-10-02T1400", spec=None)
    verify_run(runs, "verify-ver-clean-2026-10-01T1820", spec=REAL + "//eval\n")             # eval label, not a PR
    os.makedirs(os.path.join(runs, "verify-90-2026-10-02T1500"))                             # incomplete: no proof.json
    m = s.empty()
    m["specs"].append({"id": "a", "sources": [{"spec_sha256": rs.sha(DURABLE), "issue": 57}]})
    rows = {r["pr"]: r for r in s.discover(runs, m, merged)}
    assert sorted(rows) == [62, 66, 67, 70, 80, 81], "labels and incomplete runs are not candidates"
    assert rows[62]["status"] == "candidate" and rows[62]["issue"] == 60 and rows[62]["run"].endswith("T1237")
    assert "already curated (in suite as a)" in rows[66]["why"] and "OPEN, not MERGED" in rows[67]["why"]
    assert "proof is NEEDS HUMAN" in rows[70]["why"] and "report verdict is REGRESSION" in rows[80]["why"] and "no spec.cjs" in rows[81]["why"]
    assert [r["status"] for r in rows.values()].count("candidate") == 1
    s.reject(m, {"spec_sha256": rows[62]["sha"], "pr": 62}, "REJECT", "DUPLICATE of a", AT)
    assert "already curated (REJECT on 2026-10-02: DUPLICATE of a)" in s.discover(runs, m, merged)[0]["why"], "a rejected candidate is not offered again"

# ---------- curation: signals → precheck → finish ----------
def sig_for(d, src=REAL, issue=60, hint="issue-60-double-click-back.cjs"):
    return rc.build_signals(src, issue, 62, hint, "test", s.load(d), d)

def test_signals_short_circuit_an_identical_candidate():
    d, _ = suite_with_one()
    sig = sig_for(d)
    assert sig["already"] == "in suite as issue-60-double-click-back" and sig["signals"][0]["verdict"] == "identical"
    fresh = sig_for(tmp())
    assert fresh["already"] is None and fresh["new_id"] == "issue-60-double-click-back" and fresh["signals"] == []

def test_precheck():
    wt = tmp(); rel = "qa/browser/regression/specs/issue-60-double-click-back.cjs"
    write(os.path.join(wt, rel), DURABLE)
    sig = sig_for(tmp())
    assert rc.precheck(REPORT, sig, [rel], wt) == ([], "PROMOTE", "issue-60-double-click-back", os.path.join(wt, rel))
    assert "outside the allowed spec file" in rc.precheck(REPORT, sig, [rel, "qa/browser/harness.cjs"], wt)[0][0]
    write(os.path.join(wt, rel), REAL)
    assert "not durable: hard-coded wait" in rc.precheck(REPORT, sig, [rel], wt)[0][0], "the verifier's spec unchanged is not promotable"
    d, _ = suite_with_one()
    assert "PROMOTE not allowed" in rc.precheck(REPORT, sig_for(d, REAL + "//v\n"), [rel], wt)[0][0]

def gate_file(statuses, names=NAMES):
    return result(os.path.join(tmp(), "result.json"), statuses, names, {NAMES[0]: "/customer/vehicles", NAMES[1]: "/customer/dashboard", "Book a Service lands on /customer/search": "/customer/search"})

ORIG = [{"name": NAMES[0], "expected": "/customer/vehicles"}, {"name": NAMES[1], "expected": "/customer/dashboard"}]
PLAIN = REPORT.replace("`Back after double-click on Add Vehicle returns to /customer/dashboard`", "same")

def test_finish_promotes_only_a_stable_complete_spec():
    d = tmp(); draft = write(os.path.join(tmp(), "draft.cjs"), DURABLE); m = s.load(d)
    out, _ = rc.finish(PLAIN, sig_for(d), draft, ORIG, gate_file(["pass"] * 3), AT, "curate-x", m, d)
    assert out == "promoted" and s.validate(m, d) == [] and open(os.path.join(d, "specs", "issue-60-double-click-back.cjs")).read() == DURABLE
    e = m["specs"][0]
    assert e["sources"][0] == {"candidate": "test", "spec_sha256": rs.sha(REAL), "pr": 62, "issue": 60} and e["assertions"] == sorted(NAMES)
    assert e["last_result"]["runs"] == ["pass"] * 3 and e["added"] == AT

def test_finish_refuses_flaky_broken_and_weakened():
    for statuses, word in ((["pass", "fail", "pass"], "2/3 flaky"), (["fail"] * 3, "0/3 failing"), (["broken"] * 3, "0/3 broken"), (["pass"] * 2, "2/2 stable"), ([], "0/0")):
        d = tmp(); draft = write(os.path.join(tmp(), "draft.cjs"), DURABLE); m = s.load(d)
        out, msg = rc.finish(PLAIN, sig_for(d), draft, ORIG, gate_file(statuses), AT, "curate-x", m, d)
        assert out == "gate-failed" and word in msg[0], (statuses, msg)
        assert m["specs"] == [] and not os.path.exists(os.path.join(d, "specs", "issue-60-double-click-back.cjs")), "nothing enters the suite"
        assert m["rejected"][0]["decision"] == "GATE-FAILED" and word in m["rejected"][0]["reason"], "…but the attempt is on record"
    d = tmp(); draft = write(os.path.join(tmp(), "draft.cjs"), DURABLE); m = s.load(d)
    out, msg = rc.finish(PLAIN, sig_for(d), draft, ORIG, gate_file(["pass"] * 3, NAMES[:1]), AT, "curate-x", m, d)
    assert out == "refused" and "weakened" in msg[0] and m == s.empty(), "3/3 green but an original assertion is gone → not promoted"
    out, msg = rc.finish(REPORT, sig_for(d), draft, ORIG, gate_file(["pass"] * 3), AT, "curate-x", m, d)
    assert out == "refused" and "does not assert" in msg[0], "a declared rename that the spec does not make"

def test_finish_reject_and_merge():
    d, m = suite_with_one(); before = open(os.path.join(d, "specs", "issue-60-double-click-back.cjs")).read()
    variant = REAL + "// variant\n"
    rej = PLAIN.replace("**Decision: PROMOTE**", "**Decision: REJECT**").replace("| reason | — |", "| reason | DUPLICATE of issue-60-double-click-back |")
    out, _ = rc.finish(rej, sig_for(d, variant), "-", ORIG, "-", AT, "curate-y", m, d)
    assert out == "rejected" and len(m["specs"]) == 1 and m["rejected"][0]["reason"].startswith("DUPLICATE")
    assert open(os.path.join(d, "specs", "issue-60-double-click-back.cjs")).read() == before, "suite unchanged"
    mrg = PLAIN.replace("**Decision: PROMOTE**", "**Decision: MERGE INTO issue-60-double-click-back**")
    extra = NAMES + ["Book a Service lands on /customer/search"]
    merged_src = DURABLE + "// + Book a Service\n"; draft = write(os.path.join(tmp(), "draft.cjs"), merged_src)
    out, _ = rc.finish(mrg, sig_for(d, variant + "2"), draft, ORIG + [{"name": extra[2], "expected": "/customer/search"}], gate_file(["pass"] * 3, extra), AT, "curate-z", m, d)
    e = s.entry(m, "issue-60-double-click-back")
    assert out == "merged" and len(m["specs"]) == 1 and len(e["sources"]) == 2 and extra[2] in e["assertions"] and s.validate(m, d) == []
    assert open(os.path.join(d, "specs", "issue-60-double-click-back.cjs")).read() == merged_src
    out, msg = rc.finish(mrg, sig_for(d, variant + "3"), draft, ORIG, gate_file(["pass"] * 3, NAMES), AT, "curate-z", m, d)
    assert out == "refused" and "was removed" in msg[0], "a MERGE may not drop an assertion the existing spec already guards"

if __name__ == "__main__":
    tests = [t for n, t in sorted(globals().items()) if n.startswith("test_")]
    for t in tests: t()
    print(f"all {len(tests)} regression-suite rules pass")
