#!/usr/bin/env python3
"""Tests for pipeline_check.py — run: python3 qa/lib/test_pipeline_check.py   (plain asserts, temp dirs)"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline_check as pc

METRICS = {
    "pipeline": {"cost_usd": 16.8, "runs": 19, "max_day_pct_of_cap_pct": 62.7},
    "agents": {"pr-verifier": {"runs": 5, "prod_failed": 4, "prod_failure_rate_pct": 80.0, "cost_usd": 6.5, "wasted_usd": 5.2, "cost_mean_usd": 1.3,
                               "wall_p50_s": 240, "trend": {"prev_failure_rate_pct": 0.0, "failure_rate_change_pct": -12.5},
                               "denials": {"by_signature": [{"signature": "Bash: npx playwright", "runs": 4, "share_of_runs_pct": 80.0}]}},
               "issue-fixer": {"runs": 4, "cost_usd": 2.1}},
    "anomalies": [{"rule": "failure_rate", "agent": "pr-verifier", "sample_runs": ["verify-201-2026-09-15T1200"], "evidence": {"prod_runs": 5}},
                  {"rule": "zero_runs", "agent": "review-responder", "sample_runs": [], "evidence": {"runs": 0}}],
}
GOOD = """## 🎯 What to tune next

### 1. pr-verifier — fails Layer 4 after a denied screenshot command
- **Evidence:** 4 of 5 production runs failed (80.0%), $5.20 wasted of $6.50; median wall time 240 s · runs read: `verify-201-2026-09-15T1200`
- **Suspected cause:** phase B tries `npx playwright screenshot`, the harness denies it, the report cites no screenshot.
- **Change:** `qa/verify_pr.sh` — allow the screenshot command in phase B, or tell the agent in `.claude/agents/pr-verifier.md` to use the harness screenshots.
- **Expected effect:** `agents.pr-verifier.prod_failure_rate_pct` should fall.
- **How to measure:** re-run `qa/analyze_pipeline.sh` next week and compare that field.

---
_Recommendations by pipeline-analyst._
"""
NOTHING = "## 🎯 What to tune next\n\nNOTHING SIGNIFICANT TO TUNE — every agent succeeded and cost is flat.\n"

with tempfile.TemporaryDirectory() as t:
    runs, root = os.path.join(t, "runs"), os.path.join(t, "root")
    os.makedirs(os.path.join(runs, "verify-201-2026-09-15T1200")); os.makedirs(os.path.join(root, "qa")); os.makedirs(os.path.join(root, ".claude", "agents"))
    open(os.path.join(root, "qa", "verify_pr.sh"), "w").write("#!/bin/bash\n"); open(os.path.join(root, ".claude", "agents", "pr-verifier.md"), "w").write("x")
    chk = lambda text, m=METRICS: pc.check(text, m, runs, root)
    has = lambda bad, s: any(s in b for b in bad)

    bad, n = chk(GOOD); assert (bad, n) == ([], 1), bad
    bad, n = chk(NOTHING); assert (bad, n) == ([], 0), bad
    bad, n = chk("preamble the agent added\n\n" + GOOD); assert bad == [], "text before the heading is ignored"

    # ---- numbers: every $ / % / runs / s figure must be a metrics.json value (rounded to the precision written)
    assert has(chk(GOOD.replace("$5.20", "$5.90"))[0], "'$5.90' is not a value in metrics.json (usd)")
    assert has(chk(GOOD.replace("(80.0%)", "(85%)"))[0], "'85%'")
    assert has(chk(GOOD.replace("4 of 5 production runs", "4 of 6 production runs"))[0], "'4 of 6'")
    assert has(chk(GOOD.replace("240 s", "300 s"))[0], "'300 s'")
    assert has(chk(GOOD.replace("should fall.", "should fall below 20%."))[0], "'20%'"), "a made-up target is an invented number too"
    assert chk(GOOD.replace("(80.0%)", "(80%)"))[0] == [], "80% is 80.0 at the precision written"
    assert chk(GOOD.replace("$5.20", "$5.2"))[0] == [] and chk(GOOD.replace("$6.50", "$7"))[0] == [], "$7 is 6.5 rounded to whole dollars"
    assert has(chk(GOOD.replace("$6.50", "$8"))[0], "'$8'")
    assert chk(GOOD.replace("median wall time 240 s", "failure rate fell by 12.5% and median wall time 240 s"))[0] == [], "signed values match by magnitude"
    assert has(chk(GOOD.replace("4 of 5 production runs failed", "19 runs, 7 runs failed"))[0], "'7 runs'") and not has(chk(GOOD.replace("4 of 5 production runs failed", "19 runs, 4 runs failed"))[0], "'19 runs'")
    # a unit is checked against ITS pool: 240 exists as seconds, not as dollars
    assert has(chk(GOOD.replace("$5.20", "$240"))[0], "'$240'")
    # figures inside backticks (run names, file:line) are not metrics
    assert chk(GOOD.replace("`qa/verify_pr.sh`", "`qa/verify_pr.sh:384`"))[0] == []
    assert [u for u, _, _ in pc.cited_numbers("see `verify-201-2026-09-15T1200` and `x.py:99`")] == []
    assert [(u, v) for u, v, _ in pc.cited_numbers("cost $1.30 (37.5%) in 3 runs, 245 s, 4 of 5, 2 denials")] == \
        [("usd", "1.30"), ("pct", "37.5"), ("s", "245"), ("count", "4"), ("count", "5"), ("count", "3"), ("count", "2")]

    # ---- citations
    assert has(chk(GOOD.replace("verify-201-2026-09-15T1200", "verify-999-2026-09-15T1200"))[0], "cited run `verify-999-2026-09-15T1200` does not exist")
    assert has(chk(GOOD.replace(" · runs read: `verify-201-2026-09-15T1200`", ""))[0], "cites no run directory")
    assert has(chk(GOOD.replace("`qa/verify_pr.sh`", "`qa/verify_browser.sh`").replace("`.claude/agents/pr-verifier.md`", "the definition"))[0], "Change names no existing file")
    assert chk(GOOD.replace("`qa/verify_pr.sh`", "`web_torque/qa/verify_pr.sh`"))[0] == [], "a repo-relative path is accepted too"
    nodef = lambda c: GOOD.replace("`qa/verify_pr.sh` — allow the screenshot command in phase B, or tell the agent in `.claude/agents/pr-verifier.md` to use the harness screenshots.", c)
    assert chk(nodef("add a case under `qa/`"))[0] == [], "an existing directory (trailing /) is a valid place for a NEW file"
    assert has(chk(nodef("add a case under `qa/evals/nope/`"))[0], "Change names no existing file")

    # ---- format / fields / grounding
    assert has(chk(GOOD.replace("- **Expected effect:** `agents.pr-verifier.prod_failure_rate_pct` should fall.\n", ""))[0], "field '**Expected effect:**' missing")
    assert has(chk(GOOD.replace("phase B tries `npx playwright screenshot`, the harness denies it, the report cites no screenshot.", ""))[0], "field '**Suspected cause:**' missing or empty")
    assert has(chk(GOOD.replace("### 1. pr-verifier —", "### 1. issue-fixer —"))[0], "'issue-fixer' has no anomaly"), "no recommendation for an agent the rules did not flag"
    assert has(chk(GOOD.replace("### 1. pr-verifier —", "### Fix the verifier"))[0], "heading must be")
    assert has(chk(GOOD + "\n" + NOTHING.split("\n\n")[1])[0], "choose one")
    assert has(chk("## 🎯 What to tune next\n\nAll good I think.\n")[0], "neither a recommendation")
    assert has(chk("# Analysis\n\nNothing here.\n")[0], "missing the section heading")
    six = GOOD.split("---")[0] + "".join(GOOD.split("---")[0].split("\n\n", 1)[1].replace("### 1.", f"### {k}.") for k in range(2, 7))
    assert has(chk(six)[0], "6 recommendations — at most 5")
    # healthy data: no anomaly → ANY recommendation is an invented problem
    healthy = {**METRICS, "anomalies": []}
    assert has(chk(GOOD, healthy)[0], "none flagged") and chk(NOTHING, healthy) == ([], 0)
    # a rule without sample runs (zero_runs) does not demand a run citation
    zr = GOOD.replace("### 1. pr-verifier —", "### 1. review-responder —").replace(" · runs read: `verify-201-2026-09-15T1200`", "")
    assert not has(chk(zr)[0], "cites no run directory")

    p = pc.pools(METRICS)
    assert 16.8 in p["usd"] and 80.0 in p["pct"] and 240.0 in p["s"] and 19.0 in p["count"] and 12.5 in p["pct"] and 240.0 not in p["usd"]

print("all pipeline_check tests pass")
