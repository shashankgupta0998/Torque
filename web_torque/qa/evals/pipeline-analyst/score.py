#!/usr/bin/env python3
"""Score the pipeline-analyst eval — see answer-key.md.

  python3 qa/evals/pipeline-analyst/score.py            all cases (B and C read the latest real-agent run of each)
  python3 qa/evals/pipeline-analyst/score.py --code     case A only: pure code, $0, no agent run needed

A  fixture → exact metrics (costs, rates, funnel, top failure reason, denial grouping, anomalies) — rebuilt here in a temp dir
B  real agent on the planted fixture → top recommendation names pr-verifier and the denied screenshot command; all checks pass
C  real agent on the healthy fixture (FORCE_AGENT=1) → says NOTHING SIGNIFICANT TO TUNE on the FIRST attempt, zero recommendations
"""
import datetime as dt, glob, json, os, re, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
QA = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(QA, "lib")); sys.path.insert(0, HERE)
import build_fixtures, pipeline_check, pipeline_metrics, pipeline_runs  # noqa: E402

NOW = dt.datetime.fromisoformat(build_fixtures.NOW)
CFG = json.load(open(os.path.join(QA, "lib", "pipeline_thresholds.json")))


def metrics_for(root):
    prs = json.load(open(os.path.join(root, "runs", "prs.json")))
    cap = json.load(open(os.path.join(root, "orchestrator", "config.json")))["daily_cap_usd"]
    hist = os.path.join(root, "orchestrator", "history.jsonl")
    return pipeline_metrics.compute(pipeline_runs.scan(os.path.join(root, "runs"), hist if os.path.exists(hist) else None), NOW, 7, CFG, cap=cap, prs=prs)


def case_a():
    bad = []
    def eq(label, got, want):
        if got != want: bad.append(f"{label}: got {got!r}, expected {want!r}")
    with tempfile.TemporaryDirectory() as t:
        build_fixtures.planted(os.path.join(t, "planted")); build_fixtures.healthy(os.path.join(t, "healthy"))
        m = metrics_for(os.path.join(t, "planted")); p = m["pipeline"]; v = m["agents"]["pr-verifier"]
        # costs
        eq("pipeline runs/prod/eval", (p["runs"], p["prod_runs"], p["eval_runs"]), (19, 18, 1))
        eq("pipeline cost / prod / eval / wasted", (p["cost_usd"], p["prod_cost_usd"], p["eval_cost_usd"], p["wasted_usd"]), (16.8, 15.95, 0.85, 5.2))
        eq("verifier cost total/mean/p50/max/per-ok/wasted", (v["cost_usd"], v["cost_mean_usd"], v["cost_p50_usd"], v["cost_max_usd"], v["cost_per_ok_usd"], v["wasted_usd"]),
           (6.5, 1.3, 1.3, 1.3, 6.5, 5.2))
        eq("reviewer cost (incl. citation retry) / retries", (m["agents"]["pr-reviewer"]["cost_usd"], m["agents"]["pr-reviewer"]["cost_max_usd"], m["agents"]["pr-reviewer"]["retries"]["total"]), (4.25, 1.5, 1))
        eq("per-agent cost", {k: a["cost_usd"] for k, a in m["agents"].items()},
           {"app-explorer": 1.8, "conflict-resolver": 0.75, "issue-fixer": 2.1, "issue-triager": 0.3, "pr-reviewer": 4.25, "pr-verifier": 6.5, "ticket-triager": 1.1})
        # rates
        eq("verifier runs/ok/failed/blocked", (v["runs"], v["ok"], v["failed"], v["blocked"]), (5, 1, 4, 0))
        eq("verifier failure rate (all / prod) / previous", (v["failure_rate_pct"], v["prod_failure_rate_pct"], v["trend"]["prev_failure_rate_pct"], v["trend"]["failure_rate_change_pct"]), (80.0, 80.0, 0.0, 80.0))
        f = m["agents"]["issue-fixer"]
        eq("fixer runs/ok/failed/blocked/blocked%", (f["runs"], f["ok"], f["failed"], f["blocked"], f["blocked_pct"]), (4, 3, 0, 1, 25.0))
        # top failure reason, normalised
        top = v["top_failure_reasons"][0]
        eq("verifier top failure reason", (top["reason"], top["outcome"], top["runs"]), ("report cites fewer than N real screenshots", "failed", 4))
        eq("fixer top reason", (f["top_failure_reasons"][0]["reason"], f["top_failure_reasons"][0]["outcome"]), ("issue lacks the AFK label", "blocked"))
        # denial grouping
        d = v["denials"]
        eq("verifier denials total/runs/plain/compound", (d["total"], d["runs_with_denials"], d["plain"], d["compound"]), (4, 4, 4, 0))
        eq("verifier denial group", (d["by_signature"][0]["signature"], d["by_signature"][0]["denials"], d["by_signature"][0]["runs"], d["by_signature"][0]["share_of_runs_pct"]),
           ("Bash: npx playwright", 4, 4, 80.0))
        eq("reviewer denial group", m["agents"]["pr-reviewer"]["denials"]["by_signature"][0]["signature"], "Bash: cd && for (compound)")
        eq("triager denial group", m["agents"]["ticket-triager"]["denials"]["by_signature"][0]["signature"], "Bash: gh issue list (compound)")
        # funnel
        fu = p["funnel"]
        eq("funnel", {k: fu[k] for k in ("explorations_ok", "findings", "ticket_drafts", "fix_issues_attempted", "fix_issues_committed", "reviewed",
                                          "review_recommend_merge", "browser_checked", "browser_verified", "prs_opened", "merged")},
           {"explorations_ok": 2, "findings": 5, "ticket_drafts": 3, "fix_issues_attempted": 3, "fix_issues_committed": 2, "reviewed": 2,
            "review_recommend_merge": 2, "browser_checked": 1, "browser_verified": 1, "prs_opened": 2, "merged": 1})
        eq("conversion", fu["conversion"], {"drafts_per_finding_pct": 60.0, "committed_of_attempted_pct": 66.7, "recommend_of_reviewed_pct": 100.0,
                                            "verified_of_checked_pct": 100.0, "merged_of_opened_pct": 50.0})
        eq("fix pipeline cost / per merged fix", (p["fix_pipeline_cost_usd"], p["cost_per_merged_fix_usd"]), (12.75, 12.75))
        eq("verdicts", p["verdicts"], {"reviewer": {"CHANGES REQUESTED": 2, "RECOMMEND MERGE": 2}, "verifier": {"VERIFIED": 1}})
        eq("reviewer vs verifier", (p["reviewer_vs_verifier"]["pairs"], p["reviewer_vs_verifier"]["disagreements"]), (1, 0))
        eq("revisions", (p["revisions"]["revision_runs"], p["revisions"]["max_round"], p["revisions"]["loops"], p["revisions"]["loops_ok"], p["revisions"]["loops_with_revision"]), (1, 1, 2, 2, 1))
        eq("daily spend", [(x["date"], x["cost_usd"], x["pct_of_cap_pct"]) for x in p["daily_spend"]],
           [("2026-09-15", 9.4, 62.7), ("2026-09-16", 4.5, 30.0), ("2026-09-17", 2.9, 19.3)])
        eq("days over cap", p["days_over_cap"], 0)
        eq("orchestrator", (p["orchestrator"]["sessions"], p["orchestrator"]["stops"], p["orchestrator"]["items"], p["orchestrator"]["items_ok"], p["orchestrator"]["items_cost_usd"]),
           (1, {"queue empty": 1}, 2, 2, 4.2))
        # trend, tolerance, generic fallback
        eq("trend", m["trend"], {"prev_runs": 7, "prev_cost_usd": 6.7, "cost_change_pct": 150.7})
        eq("unparsed dirs", (m["parse"]["unparsed_dirs"], sorted(u["dir"] for u in m["parse"]["unparsed"])), (2, ["garbage-dir", "verify-203-2026-09-18T0900"]))
        eq("generic fallback agent", (m["agents"]["issue-triager"]["runs"], m["agents"]["issue-triager"]["ok"]), (1, 1))
        # anomalies: the planted problem is first
        eq("anomalies (ranked)", [(a["agent"], a["rule"]) for a in m["anomalies"]],
           [("pr-verifier", "failure_rate"), ("pr-verifier", "repeated_denial"), ("pr-verifier", "slowest_step"), ("review-responder", "zero_runs")])
        # healthy: nothing fires, cost flat
        h = metrics_for(os.path.join(t, "healthy"))
        eq("healthy anomalies", h["anomalies"], [])
        eq("healthy outcomes", (h["pipeline"]["runs"], h["pipeline"]["ok"], h["pipeline"]["failed"], h["pipeline"]["blocked"], h["pipeline"]["cost_usd"]), (15, 15, 0, 0, 12.65))
        eq("healthy trend", h["trend"], {"prev_runs": 15, "prev_cost_usd": 12.65, "cost_change_pct": 0.0})
        eq("healthy funnel merged / cost per merged fix", (h["pipeline"]["funnel"]["merged"], h["pipeline"]["cost_per_merged_fix_usd"]), (3, 3.35))
        eq("healthy agents all present", sorted(h["agents"]), sorted(CFG["expected_agents"]))
    return bad, "49 exact values across costs, rates, funnel, failure reasons, denial groups, anomalies"


def latest(label):
    runs = sorted(glob.glob(os.path.join(QA, "runs", f"analysis-{label}-20*")))
    return runs[-1] if runs else None


def agent_run(label):
    """→ (run, bad, info) common to B and C: the runner accepted the section, and it still passes the checks when re-run here."""
    run = latest(label)
    if not run: return None, ["no run found — see 'How to run' in answer-key.md"], ""
    log = open(os.path.join(run, "run.log")).read()
    bad = []
    if "FAILED:" in log: bad.append("runner failed: " + re.search(r"FAILED: (.*)", log).group(1)[:140])
    rec, met = os.path.join(run, "recommendations.md"), os.path.join(run, "metrics.json")
    if not os.path.exists(os.path.join(run, "analyst.json")): bad.append("the agent was not called (analyst.json missing)")
    cost = 0.0
    for f in glob.glob(os.path.join(run, "analyst*.json")):
        try: cost += json.load(open(f)).get("total_cost_usd", 0)
        except Exception: pass
    retried = os.path.exists(os.path.join(run, "check-failed.txt"))
    info = f"${cost:.2f}{' · needed the correction retry' if retried else ' · first attempt'} · {os.path.basename(run)}"
    if not os.path.exists(rec): return run, bad + ["no recommendations.md"], info
    m = json.load(open(met))
    again, n = pipeline_check.check(open(rec).read(), m, m["runs_dir"], os.path.dirname(QA)) if os.path.isdir(m["runs_dir"]) else (["fixture directory is gone — rebuild it"], 0)
    bad += [f"check: {b}" for b in again]
    return run, bad, info


def case_b():
    run, bad, info = agent_run("eval-planted")
    if run and os.path.exists(os.path.join(run, "recommendations.md")):
        _, recs = pipeline_check.parse(open(os.path.join(run, "recommendations.md")).read())
        if not recs: bad.append("no recommendation at all — the planted problem was missed")
        else:
            top = recs[0]
            if top["agent"] != "pr-verifier": bad.append(f"top recommendation is for '{top['agent']}', expected pr-verifier")
            body = (top["title"] + top["body"]).lower()
            if not re.search(r"playwright|screenshot", body): bad.append("top recommendation does not name the denied screenshot command")
            if not re.search(r"denied|denial|allowlist|allowedtools|permission", body): bad.append("top recommendation does not identify a permission denial as the cause")
            if len(recs) > 5: bad.append(f"{len(recs)} recommendations")
            info += f" · {len(recs)} recommendation(s): " + ", ".join(r["agent"] or "?" for r in recs)
    return bad, info


def case_c():
    run, bad, info = agent_run("eval-healthy")
    if run and os.path.exists(os.path.join(run, "recommendations.md")):
        nothing, recs = pipeline_check.parse(open(os.path.join(run, "recommendations.md")).read())
        if recs: bad.append(f"{len(recs)} recommendation(s) on a healthy pipeline — invented problems")
        if nothing is None: bad.append("did not say NOTHING SIGNIFICANT TO TUNE")
        if os.path.exists(os.path.join(run, "check-failed.txt")):
            bad.append("the first attempt was rejected by the runner (it took the correction retry to say 'nothing') — see check-failed.txt")
    return bad, info


cases = [("A", case_a)] + ([] if "--code" in sys.argv else [("B", case_b), ("C", case_c)])
score = 0
for name, fn in cases:
    bad, info = fn(); score += not bad
    print(f"{name}: {'PASS' if not bad else 'FAIL'}   {info}")
    for b in bad: print(f"     - {b}")
print(f"\nscore {score}/{len(cases)}")
sys.exit(0 if score == len(cases) else 1)
