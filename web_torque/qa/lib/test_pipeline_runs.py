#!/usr/bin/env python3
"""Tests for pipeline_runs.py — run: python3 qa/lib/test_pipeline_runs.py   (plain asserts, temp dirs, no network)"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline_runs as pr

def mk(root, name, files):
    d = os.path.join(root, name); os.makedirs(d)
    for f, c in files.items(): open(os.path.join(d, f), "w").write(c if isinstance(c, str) else json.dumps(c))
    return d

def res(cost, secs=10, denials=(), **kw):
    return {"total_cost_usd": cost, "duration_ms": secs * 1000, "num_turns": 2, "result": kw.get("result", ""), "is_error": kw.get("is_error", False),
            "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": c}} for c in denials]}

# ---- names
assert pr.parse_name("fix-60-2026-10-01T1512") == ("fix", "60", "2026-10-01T1512")
assert pr.parse_name("fix-60-rev1-2026-10-01T1548") == ("fix", "60-rev1", "2026-10-01T1548")
assert pr.parse_name("review-fix-57-r0-2026-10-01T1545") == ("review", "fix-57-r0", "2026-10-01T1545")
assert pr.parse_name("2026-10-02T0300-customer-bookings") == ("qa", "customer-bookings", "2026-10-02T0300")
assert pr.parse_name("garbage") is None and pr.parse_name("costs.csv") is None
# production vs eval: a number (or the loop's fix-N-rK / fix-N-vK) is production, any other label is an eval run
assert pr.target_ids("fix", "60-rev1") == (60, None, False)
assert pr.target_ids("review", "62") == (None, 62, False)
assert pr.target_ids("review", "fix-57-r0") == (57, None, False)
assert pr.target_ids("verify", "fix-57-v1") == (57, None, False)
assert pr.target_ids("review", "eval-A2")[2] is True and pr.target_ids("verify", "ver-clean")[2] is True
assert pr.target_ids("respond", "eval-B")[2] is True and pr.target_ids("qa", "customer-bookings")[2] is False

# ---- failure reasons normalise so the same cause groups
n = pr.norm_reason
assert n("report missing or has no verdict (/Users/x/qa/runs/verify-62-2026-10-01T1802/report.md)") == "report missing or has no verdict"
assert n("blocked by #62 (state: OPEN)") == n("blocked by #65 (state: OPEN)") == "blocked by #N"
assert n("review cites lines that do not exist after a retry — not posting") == n("review cites lines that do not exist — not posting")
assert n("Playwright MCP won't connect after 3 tries — see qa/runs/x/run.log — run skipped") == n("Playwright MCP won't connect (check npx on PATH) — run skipped")
assert n("agent verdict 'VERIFIED' contradicts the runner's proof 'NOT FIXED' — not posting") == n("agent verdict 'REGRESSION' contradicts the runner's proof 'VERIFIED' — not posting")
assert n("response changes more than 8 files — too large") == "response changes more than N files"

# ---- denial signatures: same command → same key; compound (prompt problem) vs plain (allowlist gap)
s = pr.denial_signature
assert s("Bash", {"command": "npx playwright screenshot http://x a.png"}) == s("Bash", {"command": "npx playwright screenshot http://y b.png"}) == "Bash: npx playwright"
assert s("Bash", {"command": "cd /a/b/review-62 && git diff abc...HEAD --stat; grep -rn x"}) == "Bash: cd && git diff (compound)"
assert s("Bash", {"command": "cd /w/qa/runs/review-eval-A/ && for f in pr.json; do cat $f; done"}) == "Bash: cd && for (compound)"
assert s("Bash", {"command": "bash qa/verify.sh"}) == "Bash: bash qa/verify.sh"
assert s("Bash", {"command": "/Users/x/wt/web_torque/qa/verify.sh 2>&1 | tail -15"}) == "Bash: qa/verify.sh (compound)"
assert s("Bash", {"command": "git -C /w/t diff --stat a b"}) == "Bash: git diff"
assert s("Bash", {"command": "D=qa/runs/v && node qa/browser/harness.cjs $PWD/$D/spec.cjs"}) == "Bash: node browser/harness.cjs (compound)"
assert s("Bash", {"command": "python3 - <<'E'\nprint(1)\nE"}) == "Bash: python3 - (compound)"
assert s("Write", {"file_path": "/Users/x/web_torque/qa/findings/2026-10-01-a.md"}) == "Write: qa/findings/*"
assert s("mcp__playwright__browser_click", {}) == "mcp__playwright__browser_click"
assert s("Bash", None) == "Bash: cd" or s("Bash", None).startswith("Bash")          # malformed input must not crash

# ---- wall time
assert pr.wall_seconds("[10:00:00] a\nx\n[10:01:30] b\n") == 90
assert pr.wall_seconds("[23:59:50] a\n[00:00:10] b\n") == 20                         # across midnight
assert pr.wall_seconds("no stamps") is None

with tempfile.TemporaryDirectory() as t:
    # fix: committed → ok
    mk(t, "fix-57-2026-10-01T1544", {"fixer.json": res(0.63, 36, ["mkdir -p qa/prs; git status --short"]),
        "run.log": "[15:44:16] running issue-fixer on #57\nfixer: cost $0.63, 36s, denials 1\n[15:45:02] VERIFY: PASS (independent)\n[15:45:02] committed ee2079d on fix/57-x (not pushed)\n"})
    # fix: agent ran, runner rejected → failed (money spent)
    mk(t, "fix-60-2026-10-01T1512", {"fixer.json": res(0.86, 89), "run.log": "[15:12:41] running issue-fixer on #60\n[15:14:14] FAILED: agent did not report READY (see /x/run.log)\n"})
    # fix: preflight stop, no agent → blocked ($0)
    mk(t, "fix-59-2026-10-01T1320", {"run.log": "[13:20:30] FAILED: issue lacks the AFK label\n"})
    # an agent reply that merely CONTAINS the word FAILED is not a runner failure (only stamped lines count)
    mk(t, "fix-61-2026-10-01T1600", {"fixer.json": res(0.5, 30, result="the test FAILED: before my fix"),
        "run.log": "--- agent reply ---\nFAILED: this is the agent talking\n[16:01:00] committed abc on fix/61-x (not pushed)\n"})
    # review: verdict + citation retry; cost = both result files
    mk(t, "review-ver-clean-2026-10-02T1251", {"reviewer.json": res(0.94, 53), "reviewer-retry.json": res(0.78, 37),
        "review.md": "## 🤖 Agent review\n\n**Verdict: RECOMMEND MERGE** — fine\n",
        "run.log": "[12:51:28] reviewing PR #ver-clean\n[12:52:32] INVALID citations — retrying once with the list:\n[12:53:13] citations fixed on retry\n"})
    # verify: DONE verdict; PR → issue through the saved pr.json
    mk(t, "verify-66-2026-10-02T1041", {"phaseA.json": res(0.58, 64), "phaseB.json": res(0.77, 64), "pr.json": {"headRefName": "fix/57-fix-customer", "body": ""},
        "run.log": "[10:41:00] phase A: agent writes the spec\n[10:45:00] proof verdict: VERIFIED \n[10:49:29] DONE: VERIFIED\n"})
    # verify: killed mid-run, empty result file → incomplete, broken file recorded, no crash
    mk(t, "verify-62-2026-10-02T1055", {"phaseA.json": "", "run.log": "[11:05:01] phase A: agent writes the spec (BASE only)\n"})
    # QA: two agents in one directory
    mk(t, "2026-10-02T1842-customer-bookings", {"explorer.json": res(1.09, 120, result="> - S1: 1\n> - S2: 2\n> - S3: 3\n> - FEAT: 0\n"), "triager.json": res(0.64, 46),
        "run.log": "[18:43:07] [started] Exploring\n[18:46:03] [done] 1 new draft(s) to review in qa/tickets/x\n"})
    mk(t, "2026-10-02T0300-customer-bookings", {"run.log": "[03:00:30] Playwright MCP not connected (attempt 1/3):\n[03:01:38] Playwright MCP not connected (attempt 2/3):\n"
        "[03:03:27] [FAILED] Playwright MCP won't connect after 3 tries — see qa/runs/x/run.log — run skipped\n"})
    mk(t, "2026-10-03T0300-customer-bookings", {"explorer.json": res(0.9, 60), "triager.json": res(0.5, 20, is_error=True),
        "run.log": "[03:00:07] [started] Exploring\n[03:02:00] [FAILED] Triager failed — see x\n"})
    # a kind nobody has written a parser for → generic fallback, agent named by the injected definition
    mk(t, "audit-12-2026-10-02T1500", {"agents.json": {"dependency-auditor-trusted": {}}, "auditor.json": res(0.4, 20), "run.log": "[15:00:00] auditing\n[15:00:30] saved\n"})
    mk(t, "audit-13-2026-10-02T1600", {"auditor.json": res(0.4, 20), "run.log": "[16:00:00] auditing\n[16:00:30] FAILED: report has no summary\n"})
    # malformed: no timestamp · empty directory · binary junk as run.log → counted, never raised
    os.makedirs(os.path.join(t, "scratch")); os.makedirs(os.path.join(t, "verify-62-2026-10-01T1734"))
    mk(t, "resolve-9-2026-10-02T1700", {"resolver.json": "{not json", "run.log": "\x00\xff garbage"})
    open(os.path.join(t, "loop-57-2026-10-01T1544.log"), "w").write(
        "[15:44:12] fixing #57\n[15:47:16] final: RECOMMEND MERGE after 0 revision(s)\n[15:47:24] DONE: https://github.com/o/Torque/pull/66 — RECOMMEND MERGE\n")
    open(os.path.join(t, "loop-65-2026-10-01T1543.log"), "w").write("[15:43:39] fixing #65\n[15:43:40] fixer did not produce a commit: [15:43:40] FAILED: blocked by #62 (state: OPEN)\n")
    open(os.path.join(t, "orchestrator-2026-10-02T1846.log"), "w").write(
        "[12:09:35] lock: not taken (dry run)\n[12:09:37] stop: queue empty — nothing\n[12:09:37] done: 0 item(s) · 0 ok · $0.00\n"
        "[18:46:03] lock: free\n[18:46:04] stop: budget: $10.49 spent today + ~$6.00 for the next item > $15.00 cap\n[18:46:04] done: 0 item(s) · 0 ok · $0.00\n")
    open(os.path.join(t, "nightly-2026-10-02T1842.log"), "w").write("[18:42:38] ▶ app up\n")
    open(os.path.join(t, "costs.csv"), "w").write("run,charter\n")
    hist = os.path.join(t, "history.jsonl")
    open(hist, "w").write(json.dumps({"at": "2026-10-02T1846", "issue": 57, "ok": True, "cost": 2.5}) + "\nbroken line\n" + json.dumps({"at": "2026-10-02T1846", "pr": 62, "ok": False}) + "\n")

    sc = pr.scan(t, hist)
    by = {(r["dir"], r["agent"]): r for r in sc["runs"]}
    g = lambda d, a: by[(d, a)]
    r = g("fix-57-2026-10-01T1544", "issue-fixer")
    assert (r["outcome"], r["verdict"], r["cost_usd"], r["issue"], r["eval"], r["ts"]) == ("ok", "COMMITTED", 0.63, 57, False, "2026-10-01T15:44")
    assert r["denials"] == ["Bash: mkdir (compound)"] and r["wall_s"] == 46
    r = g("fix-60-2026-10-01T1512", "issue-fixer")
    assert (r["outcome"], r["reason"]) == ("failed", "agent did not report READY")
    r = g("fix-59-2026-10-01T1320", "issue-fixer")
    assert (r["outcome"], r["reason"], r["cost_usd"]) == ("blocked", "issue lacks the AFK label", 0)
    assert g("fix-61-2026-10-01T1600", "issue-fixer")["outcome"] == "ok", "an unstamped FAILED in an agent reply is not a runner failure"
    r = g("review-ver-clean-2026-10-02T1251", "pr-reviewer")
    assert (r["outcome"], r["verdict"], r["retries"], r["eval"]) == ("ok", "RECOMMEND MERGE", 1, True) and abs(r["cost_usd"] - 1.72) < 1e-9
    assert sorted(s["name"] for s in r["stages"]) == ["reviewer", "reviewer-retry"]
    r = g("verify-66-2026-10-02T1041", "pr-verifier")
    assert (r["outcome"], r["verdict"], r["pr"], r["issue"], r["extra"]["proof"]) == ("ok", "VERIFIED", 66, 57, "VERIFIED") and r["wall_s"] == 509
    r = g("verify-62-2026-10-02T1055", "pr-verifier")
    assert r["outcome"] == "incomplete" and r["extra"]["broken_files"] == ["phaseA.json"] and r["cost_usd"] == 0
    ex, tr = g("2026-10-02T1842-customer-bookings", "app-explorer"), g("2026-10-02T1842-customer-bookings", "ticket-triager")
    assert (ex["outcome"], ex["extra"]["findings"], ex["cost_usd"]) == ("ok", 6, 1.09) and (tr["outcome"], tr["extra"]["drafts"], tr["cost_usd"]) == ("ok", 1, 0.64)
    ex = g("2026-10-02T0300-customer-bookings", "app-explorer")
    assert (ex["outcome"], ex["reason"], ex["retries"]) == ("blocked", "Playwright MCP won't connect", 2)
    assert ("2026-10-02T0300-customer-bookings", "ticket-triager") not in by, "the triager never ran in a blocked QA run"
    assert g("2026-10-03T0300-customer-bookings", "app-explorer")["outcome"] == "ok"
    assert g("2026-10-03T0300-customer-bookings", "ticket-triager")["outcome"] == "failed"
    r = g("audit-12-2026-10-02T1500", "dependency-auditor")
    assert (r["kind"], r["outcome"], r["cost_usd"]) == ("audit", "ok", 0.4)
    r = g("audit-13-2026-10-02T1600", "audit")
    assert (r["outcome"], r["reason"]) == ("failed", "report has no summary")
    r = g("resolve-9-2026-10-02T1700", "conflict-resolver")
    assert r["outcome"] == "incomplete" and r["extra"]["broken_files"] == ["resolver.json"]
    assert sorted(u["dir"] for u in sc["unparsed"]) == ["scratch", "verify-62-2026-10-01T1734"], sc["unparsed"]
    assert sc["dirs_seen"] == 15 and sc["other_logs"] == ["nightly-2026-10-02T1842.log"]
    l57, l65 = sorted(sc["loops"], key=lambda l: l["issue"])
    assert (l57["outcome"], l57["pr"], l57["final"], l57["revisions"]) == ("ok", 66, "RECOMMEND MERGE", 0)
    assert (l65["outcome"], l65["pr"]) == ("failed", None) and l65["reason"].startswith("fixer did not produce a commit")
    assert [(o["dry_run"], o["stop"]) for o in sc["orchestrator"]] == [(True, "queue empty"), (False, "budget")]
    assert [(h["ok"], h["what"], h["cost_usd"]) for h in sc["history"]] == [(True, "fix", 2.5), (False, "resolve", 0.0)]
    assert pr.scan(t, exclude=("fix-57-2026-10-01T1544",))["dirs_seen"] == 14
    assert pr.scan(os.path.join(t, "does-not-exist"))["runs"] == []

print("all pipeline_runs tests pass")
