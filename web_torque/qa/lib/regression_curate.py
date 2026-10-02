#!/usr/bin/env python3
"""Glue between qa/curate_regression.sh and the rules in regression_spec.py / regression_suite.py.
The agent only proposes; these three steps decide what enters the suite (tested in test_regression_curate.py):

  signals  <candidate.cjs> <out.json> [--issue N] [--pr N] [--hint name] [--label text]
           before the agent: sha, duplicate signals vs the suite, the id a promoted spec must take.
           Prints ALREADY=<why> when this exact candidate was curated before (→ the runner stops, $0).
  precheck <report.md> <signals.json> <changed.txt> <worktree web_torque dir>
           after the agent, before the browser gate: decision well-formed and allowed, only the one spec file
           changed, spec is durable. Prints DECISION= TARGET= SPEC=; exit 1 with BAD lines otherwise.
  finish   <report.md> <signals.json> <draft spec | -> <original.json> <gate result.json | -> <at> <run>
           after the gate: 3/3 stable, every original assertion still guarded, manifest entry complete →
           copy the spec into the suite and write the manifest. Prints OUTCOME=promoted|merged|rejected|gate-failed|refused.
SUITE=<dir> overrides the suite (default qa/browser/regression).
"""
import json, os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regression_spec as rs
import regression_suite as suite_lib

REL = "qa/browser/regression"


def suite_dir():
    return os.environ.get("SUITE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "browser", "regression")


def build_signals(cand_src, issue, pr, hint, label, m, suite):
    sig = rs.duplicate_signals(cand_src, issue, suite_lib.dedupe_entries(m, suite))
    return {"sha": rs.sha(cand_src), "issue": issue, "pr": pr, "label": label,
            "already": suite_lib.known_shas(m).get(rs.sha(cand_src)),
            "new_id": suite_lib.new_id(issue, hint, taken=[e["id"] for e in m["specs"]]),
            "signals": sig, "active_ids": [e["id"] for e in suite_lib.active(m)],
            "suite": [{"id": e["id"], "status": e["status"], "proves": e["proves"], "routes": e["routes"]} for e in m["specs"]]}


def precheck(report, sig, changed, wt_dir):
    """→ (problems, decision, target id, spec path in the worktree)"""
    rep = rs.parse_report(report)
    bad = rs.decision_problems(rep, sig["signals"], sig["new_id"], sig["active_ids"])
    if bad:
        return bad, rep["decision"], None, None
    target = {"PROMOTE": sig["new_id"], "MERGE": rep["target"], "REJECT": None}[rep["decision"]]
    rel = f"{REL}/specs/{target}.cjs" if target else None
    bad += rs.tree_problems(changed, rep["decision"], rel)
    path = os.path.join(wt_dir, rel) if rel else None
    if path and os.path.exists(path):
        bad += [f"not durable: {p}" for p in rs.durability_problems(open(path).read(), sig["issue"])]
    return bad, rep["decision"], target, path


def finish(report, sig, draft, original, gate_json, at, run, m, suite):
    """Mutates m and the suite dir only when everything holds. → (outcome, [messages])"""
    rep = rs.parse_report(report)
    source = {"candidate": sig["label"], "spec_sha256": sig["sha"], **({"pr": sig["pr"]} if sig["pr"] is not None else {}),
              **({"issue": sig["issue"]} if sig["issue"] is not None else {})}
    if rep["decision"] == "REJECT":
        suite_lib.reject(m, source, "REJECT", rep["fields"].get("reason", ""), at)
        return "rejected", [rep["fields"].get("reason", "")]
    target = sig["new_id"] if rep["decision"] == "PROMOTE" else rep["target"]
    statuses, every_run, run1 = suite_lib.harness_runs(gate_json)
    ok, text = suite_lib.gate(statuses)
    if not ok:
        suite_lib.reject(m, source, "GATE-FAILED", f"{rep['decision']} {target}: flake gate {text} ({' '.join(statuses) or 'no runs'})", at)
        return "gate-failed", [f"flake gate: {text} — needs {suite_lib.GATE_RUNS}/{suite_lib.GATE_RUNS} passes on current main"]
    promoted = [a for a in run1 if a["name"] in every_run]
    old = suite_lib.entry(m, target)
    bad = rs.coverage_problems(original, promoted, rep["renames"], keep=old["assertions"] if old else ())
    if bad:
        return "refused", [f"weakened: {b}" for b in bad]
    src, dest = open(draft).read(), os.path.join(suite, "specs", f"{target}.cjs")
    names = [a["name"] for a in promoted]
    if old:
        suite_lib.merge_into(old, rep["fields"].get("proves", ""), src, source, names, at, statuses, run)
    else:
        m["specs"].append(suite_lib.make_entry(target, rep["fields"]["proves"], src, source, names, at, statuses, run))
    backup = open(dest).read() if os.path.exists(dest) else None
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(draft, dest)
    bad = suite_lib.validate(m, suite)
    if bad:                                           # never leave a half-written suite behind
        if backup is None: os.remove(dest)
        else: open(dest, "w").write(backup)
        return "refused", [f"manifest entry incomplete: {b}" for b in bad]
    return ("merged" if old else "promoted"), [f"{target}: {text}, {len(names)} assertion(s)"]


def main():
    a = sys.argv[1:]
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    num = lambda v: int(v) if v and v.isdigit() else None
    suite = suite_dir()
    if a and a[0] == "signals":
        sig = build_signals(open(a[1]).read(), num(opt("--issue")), num(opt("--pr")), opt("--hint") or a[1], opt("--label") or a[1], suite_lib.load(suite), suite)
        json.dump(sig, open(a[2], "w"), indent=1)
        top = sig["signals"][0] if sig["signals"] else None
        print(f"NEW_ID={sig['new_id']}\nALREADY={sig['already'] or ''}\nTOP={top['verdict'] + ' ' + top['id'] if top else 'suite is empty'}")
    elif a and a[0] == "precheck":
        changed = [l.strip() for l in open(a[3]) if l.strip()]
        bad, decision, target, path = precheck(open(a[1]).read(), json.load(open(a[2])), changed, a[4])
        for b in bad: print(f"  BAD {b}")
        print(f"DECISION={decision or ''}\nTARGET={target or ''}\nSPEC={path or ''}")
        sys.exit(1 if bad else 0)
    elif a and a[0] == "finish":
        m = suite_lib.load(suite)
        outcome, msgs = finish(open(a[1]).read(), json.load(open(a[2])), a[3], json.load(open(a[4])), a[5], a[6], a[7], m, suite)
        if outcome != "refused":
            suite_lib.save(suite, m)
        for x in msgs: print(f"  {x}")
        print(f"OUTCOME={outcome}")
        sys.exit(0 if outcome in ("promoted", "merged", "rejected") else 1)
    else:
        print(__doc__); sys.exit(2)


if __name__ == "__main__":
    main()
