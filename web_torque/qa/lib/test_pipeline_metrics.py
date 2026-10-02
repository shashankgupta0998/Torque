#!/usr/bin/env python3
"""Tests for pipeline_metrics.py — run: python3 qa/lib/test_pipeline_metrics.py   (pure functions on hand-made records)"""
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline_metrics as pm

CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline_thresholds.json")))
NOW = dt.datetime(2026, 9, 20, 12, 0)

def rec(kind, target, day, outcome="ok", cost=1.0, agent=None, verdict=None, reason=None, denials=(), wall=60, issue=None, pr=None, ev=False, retries=0, extra=None):
    agent = agent or {"fix": "issue-fixer", "review": "pr-reviewer", "verify": "pr-verifier", "resolve": "conflict-resolver", "respond": "review-responder"}[kind]
    ts = f"2026-09-{day:02d}T10:00"
    return {"dir": f"{kind}-{target}-{ts.replace(':', '')}", "path": "", "kind": kind, "agent": agent, "target": str(target), "issue": issue, "pr": pr, "eval": ev,
            "ts": ts, "outcome": outcome, "reason": reason, "reason_raw": reason, "cost_usd": cost, "agent_s": 30.0, "wall_s": wall, "turns": 2, "out_tokens": 100,
            "denials": list(denials), "retries": retries, "verdict": verdict, "stages": [{"name": "main", "cost_usd": cost, "agent_s": 30.0, "denials": len(denials)}] if cost else [],
            "extra": extra or {}}

def scan(runs, **kw):
    return {"runs": runs, "loops": kw.get("loops", []), "orchestrator": kw.get("orch", []), "history": kw.get("history", []), "unparsed": kw.get("unparsed", []),
            "dirs_seen": len(runs), "logs_seen": 0, "other_logs": []}

def rules(m, agent=None):
    return sorted(a["rule"] for a in m["anomalies"] if agent is None or a["agent"] == agent)

# ---- per-agent stats: outcomes, cost distribution, cost per success, denial grouping
rs = [rec("verify", 201, 15, "failed", 1.30, reason="report cites fewer than N real screenshots", denials=["Bash: npx playwright"], pr=201),
      rec("verify", 201, 16, "failed", 1.30, reason="report cites fewer than N real screenshots", denials=["Bash: npx playwright", "Bash: cd && ls (compound)"], pr=201),
      rec("verify", 202, 16, "ok", 1.50, verdict="VERIFIED", pr=202),
      rec("verify", 203, 17, "blocked", 0, reason="PR is MERGED", pr=203),
      rec("verify", "ver-clean", 17, "ok", 0.90, verdict="VERIFIED", ev=True)]
a = pm.agent_stats(rs)
assert (a["runs"], a["prod_runs"], a["eval_runs"], a["ok"], a["failed"], a["blocked"]) == (5, 4, 1, 2, 2, 1)
assert (a["failure_rate_pct"], a["prod_failure_rate_pct"], a["ok_pct"], a["blocked_pct"]) == (40.0, 50.0, 40.0, 20.0)
assert (a["cost_usd"], a["cost_mean_usd"], a["cost_p50_usd"], a["cost_max_usd"]) == (5.0, 1.25, 1.3, 1.5), "blocked $0 runs do not drag the mean down"
assert a["cost_per_ok_usd"] == 2.5 and a["wasted_usd"] == 2.6 and a["cost_max_run"] == "verify-202-2026-09-16T1000"
top = a["top_failure_reasons"][0]
assert (top["reason"], top["outcome"], top["runs"]) == ("report cites fewer than N real screenshots", "failed", 2)
d = a["denials"]
assert (d["total"], d["runs_with_denials"], d["compound"], d["plain"]) == (3, 2, 1, 2)
assert (d["by_signature"][0]["signature"], d["by_signature"][0]["runs"], d["by_signature"][0]["share_of_runs_pct"]) == ("Bash: npx playwright", 2, 40.0)
assert a["reruns"] == {"targets": 3, "max_runs_per_target": 2, "most_rerun_target": "201"}
assert a["verdicts"] == {"VERIFIED": 2}
assert pm.agent_stats([rec("fix", 1, 15, "blocked", 0)])["cost_mean_usd"] is None      # no priced run → no mean, no crash

# ---- windows + trend
runs = [rec("fix", 1, 15, cost=1.5), rec("fix", 2, 16, cost=1.5), rec("fix", 3, 17, cost=1.5),          # current
        rec("fix", 4, 8, cost=1.0), rec("fix", 5, 9, cost=1.0), rec("fix", 6, 10, cost=1.0),             # previous
        rec("fix", 7, 1, cost=9.0)]                                                                       # older: ignored
m = pm.compute(scan(runs), NOW, 7, CFG, cap=15)
f = m["agents"]["issue-fixer"]
assert (f["runs"], f["trend"]["prev_runs"], f["trend"]["prev_cost_mean_usd"], f["trend"]["cost_mean_change_pct"]) == (3, 3, 1.0, 50.0)
assert m["trend"] == {"prev_runs": 3, "prev_cost_usd": 3.0, "cost_change_pct": 50.0}
assert m["window"]["start"] == "2026-09-13T12:00" and m["window"]["prev_start"] == "2026-09-06T12:00"
assert "cost_spike" in rules(m, "issue-fixer"), "mean ×1.5 vs the previous window is a cost spike"
runs[0]["cost_usd"] = runs[1]["cost_usd"] = runs[2]["cost_usd"] = 1.4
assert "cost_spike" not in rules(pm.compute(scan(runs), NOW, 7, CFG, cap=15), "issue-fixer"), "×1.4 is below the 1.5 threshold"
m2 = pm.compute(scan(runs), NOW, 7, CFG, since=dt.datetime(2026, 9, 16, 0, 0))                           # --since: window and equal previous window
assert m2["agents"]["issue-fixer"]["runs"] == 2 and m2["window"]["prev_start"] == "2026-09-11T12:00"
assert "total_cost_usd" not in m, "metrics.json lives under qa/runs/: a top-level total_cost_usd would be counted as spend by the budget guard"

# ---- anomaly rules fire at their thresholds and not below
def verifier(n_fail, n_ok, denial=None, day0=14):
    return [rec("verify", 300 + i, day0 + i % 5, "failed", 1.3, reason="report missing or has no verdict", denials=[denial] if denial else [], pr=300 + i) for i in range(n_fail)] + \
           [rec("verify", 400 + i, day0 + i % 5, "ok", 1.3, verdict="VERIFIED", pr=400 + i) for i in range(n_ok)]
m = pm.compute(scan(verifier(4, 1, "Bash: npx playwright")), NOW, 7, CFG)
assert rules(m, "pr-verifier") == ["failure_rate", "repeated_denial"]
top = m["anomalies"][0]
assert (top["rule"], top["agent"]) == ("failure_rate", "pr-verifier"), "the failing agent ranks first"
assert top["evidence"] == {"prod_failed": 4, "prod_runs": 5, "prod_failure_rate_pct": 80.0, "wasted_usd": 5.2,
                           "top_reason": "report missing or has no verdict", "top_reason_runs": 4}
assert len(top["sample_runs"]) == 3 and "allowlist" in next(x for x in m["anomalies"] if x["rule"] == "repeated_denial")["message"]
assert "prompt" in next(x for x in pm.compute(scan(verifier(4, 1, "Bash: cd && for (compound)")), NOW, 7, CFG)["anomalies"] if x["rule"] == "repeated_denial")["message"]
assert "failure_rate" not in rules(pm.compute(scan(verifier(1, 4)), NOW, 7, CFG)), "20% is below the 30% threshold"
assert "failure_rate" not in rules(pm.compute(scan(verifier(2, 0)), NOW, 7, CFG)), "2 runs is below min_runs — small samples are noise"
ev = verifier(4, 1)
for r in ev: r["eval"] = True
assert "failure_rate" not in rules(pm.compute(scan(ev), NOW, 7, CFG)), "eval runs fail on purpose (negative cases) — only production failures count"
assert "repeated_denial" not in rules(pm.compute(scan(verifier(2, 3, "Bash: npx playwright")), NOW, 7, CFG)), "2 runs with the denial is below 3"
# failure-rate rise vs the previous window (below the absolute threshold, but +25 points)
rise = verifier(1, 3) + [rec("verify", 500 + i, 8, "ok", 1.3, verdict="VERIFIED", pr=500 + i) for i in range(4)]
assert "failure_rate_rise" in rules(pm.compute(scan(rise), NOW, 7, CFG), "pr-verifier")
# zero runs: every expected agent that did not run is listed; an agent that ran is not
z = rules(pm.compute(scan([rec("fix", 1, 15)]), NOW, 7, CFG))
assert z.count("zero_runs") == len(CFG["expected_agents"]) - 1
# slowest step: needs a clear margin (×2 over the median of the others)
slow = [rec("fix", i, 15, wall=60) for i in range(3)] + [rec("review", f"fix-{i}-r0", 15, wall=80, verdict="RECOMMEND MERGE") for i in range(3)] + \
       [rec("verify", 600 + i, 15, wall=240, verdict="VERIFIED", pr=600 + i) for i in range(3)]
m = pm.compute(scan(slow), NOW, 7, CFG)
assert [x["agent"] for x in m["anomalies"] if x["rule"] == "slowest_step"] == ["pr-verifier"]
for r in slow: r["wall_s"] = 100 if r["kind"] == "verify" else r["wall_s"]
assert "slowest_step" not in rules(pm.compute(scan(slow), NOW, 7, CFG))
# cost outlier: one run ≥ 2× the agent's median
out = [rec("fix", i, 15, cost=1.0) for i in range(3)] + [rec("fix", 9, 16, cost=2.5)]
assert "cost_outlier" in rules(pm.compute(scan(out), NOW, 7, CFG), "issue-fixer")
# budget: a day at ≥ 90% of the cap
b = pm.compute(scan([rec("fix", i, 15, cost=5.0) for i in range(3)]), NOW, 7, CFG, cap=15)
assert "budget" in rules(b, "pipeline") and b["pipeline"]["max_day_pct_of_cap_pct"] == 100.0 and b["pipeline"]["days_over_cap"] == 0
assert "budget" not in rules(pm.compute(scan([rec("fix", i, 15, cost=4.0) for i in range(3)]), NOW, 7, CFG, cap=15), "pipeline")
# reruns of one target
assert "reruns" in rules(pm.compute(scan([rec("verify", 62, 14 + i, verdict="VERIFIED", pr=62) for i in range(5)]), NOW, 7, CFG), "pr-verifier")

# ---- pipeline: funnel, reviewer↔verifier, merged (GitHub UTC times → local), cost per merged fix
runs = [rec("qa", "customer-bookings", 15, agent="app-explorer", extra={"findings": 4}), rec("qa", "customer-bookings", 15, agent="ticket-triager", cost=0.5, extra={"drafts": 2}),
        rec("fix", "101", 15, verdict="COMMITTED", issue=101), rec("fix", "102", 15, "failed", reason="agent did not report READY", issue=102),
        rec("fix", "101-rev1", 15, verdict="COMMITTED", issue=101, extra={"revision": 1}),
        rec("review", "fix-101-r0", 15, verdict="CHANGES REQUESTED", issue=101), rec("review", "fix-101-r1", 16, verdict="RECOMMEND MERGE", issue=101),
        rec("verify", 201, 16, verdict="NOT FIXED", pr=201),                       # PR 201 is issue 101 (from prs.json) → disagrees with the review
        rec("review", "eval-A", 16, verdict="RECOMMEND MERGE", ev=True)]
prs = [{"number": 201, "headRefName": "fix/101-x", "body": "", "createdAt": "2026-09-15T06:00:00Z", "mergedAt": "2026-09-18T06:00:00Z"},
       {"number": 202, "headRefName": "feat/human", "body": "", "createdAt": "2026-09-15T06:00:00Z", "mergedAt": "2026-09-16T06:00:00Z"},
       {"number": 150, "headRefName": "fix/50-old", "body": "", "createdAt": "2026-08-01T06:00:00Z", "mergedAt": "2026-08-02T06:00:00Z"}]
m = pm.compute(scan(runs), NOW, 7, CFG, cap=15, prs=prs)
p = m["pipeline"]; fu = p["funnel"]
assert (fu["explorations_ok"], fu["findings"], fu["ticket_drafts"], fu["conversion"]["drafts_per_finding_pct"]) == (1, 4, 2, 50.0)
assert (fu["fix_issues_attempted"], fu["fix_issues_committed"], fu["conversion"]["committed_of_attempted_pct"]) == (2, 1, 50.0)
assert (fu["reviewed"], fu["review_recommend_merge"]) == (1, 1), "the latest verdict per issue counts, eval reviews are not in the funnel"
assert (fu["browser_checked"], fu["browser_verified"], fu["prs_opened"], fu["merged"]) == (1, 0, 1, 1), "only fix/* PRs merged inside the window"
assert (p["fix_pipeline_cost_usd"], p["cost_per_merged_fix_usd"], p["eval_cost_usd"]) == (6.0, 6.0, 1.0)
rv = p["reviewer_vs_verifier"]
assert (rv["pairs"], rv["disagreements"], rv["disagreement_pct"]) == (1, 1, 100.0) and rv["cases"][0]["target"] == "issue:101"
assert p["verdicts"]["reviewer"] == {"CHANGES REQUESTED": 1, "RECOMMEND MERGE": 2} and p["verdicts"]["verifier"] == {"NOT FIXED": 1}
assert (p["revisions"]["revision_runs"], p["revisions"]["max_round"]) == (1, 1)
assert pm.compute(scan(runs), NOW, 7, CFG)["pipeline"]["funnel"]["merged"] is None, "no PR list → merged is unknown, not 0"
assert pm.compute(scan(runs), NOW, 7, CFG)["pipeline"]["cost_per_merged_fix_usd"] is None
assert [d["date"] for d in p["daily_spend"]] == ["2026-09-15", "2026-09-16"] and p["daily_spend"][0]["cost_usd"] == 5.5

# ---- empty and degenerate input never crash; the markdown always renders
e = pm.compute(scan([], unparsed=[{"dir": "junk", "why": "no run.log"}]), NOW, 7, CFG, cap=15)
assert e["pipeline"]["runs"] == 0 and e["parse"]["unparsed_dirs"] == 1 and e["pipeline"]["max_day_usd"] is None
assert "0 runs" in pm.render_md(e) and "junk" in pm.render_md(e)
md = pm.render_md(m)
for s in ("### Per agent", "### Where runs die", "### Permission denials", "### Funnel", "### Daily spend", "### Trend", "### Anomalies"): assert s in md, s
e["runs_dir"] = "/x"; assert "No anomaly rule fired" in pm.render_brief({**e, "anomalies": []})

print("all pipeline_metrics tests pass")
