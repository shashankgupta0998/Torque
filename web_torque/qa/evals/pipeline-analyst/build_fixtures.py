#!/usr/bin/env python3
"""Build the pipeline-analyst eval fixtures: two synthetic qa/ trees with KNOWN contents (see answer-key.md).

  python3 qa/evals/pipeline-analyst/build_fixtures.py <out-dir>
  → <out-dir>/planted/{runs/,orchestrator/}   one clear problem: pr-verifier fails 4 of 5 runs, same denied command
    <out-dir>/healthy/{runs/,orchestrator/}   everything succeeds, cost flat week over week → nothing to tune

Generated (not checked in) so the fixture's result JSONs never sit under a real qa/runs/ — the orchestrator's budget
guard sums every total_cost_usd it finds there. Analyse them with NOW=2026-09-20T12:00 (window 7 days).
Run directories are written in the same shapes the real runners produce (run.log lines, claude -p result JSON).
"""
import json, os, shutil, sys

NOW = "2026-09-20T12:00"


def result(cost, secs, text="", denials=(), is_error=False):
    return {"type": "result", "subtype": "success", "is_error": is_error, "total_cost_usd": cost, "duration_ms": int(secs * 1000),
            "num_turns": 2, "usage": {"output_tokens": 400}, "result": text,
            "permission_denials": [{"tool_name": "Bash", "tool_use_id": f"toolu_{i}", "tool_input": {"command": c}} for i, c in enumerate(denials)]}


class Tree:
    def __init__(self, root):
        self.root, self.runs = root, os.path.join(root, "runs")
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(self.runs); os.makedirs(os.path.join(root, "orchestrator"))
        json.dump({"daily_cap_usd": 15, "est_item_usd": 6, "max_open_agent_prs": 5, "max_attempts": 2, "lock_max_age_min": 180},
                  open(os.path.join(root, "orchestrator", "config.json"), "w"))

    def put(self, name, files):
        d = os.path.join(self.runs, name); os.makedirs(d, exist_ok=True)
        for f, c in files.items():
            with open(os.path.join(d, f), "w") as fh:
                fh.write(c if isinstance(c, str) else json.dumps(c, indent=1))

    def top(self, name, text):
        open(os.path.join(self.runs, name), "w").write(text)

    # ---- one helper per runner, mirroring what the real script writes
    def qa(self, ts, ecost, esecs, findings, tcost, tsecs, drafts, tdenials=()):
        s1, s2, s3 = findings
        self.put(f"{ts}-customer-bookings", {
            "explorer.json": result(ecost, esecs, f"> Findings file: qa/findings/{ts}-customer-bookings.md\n>\n> Counts by severity:\n> - S1: {s1}\n> - S2: {s2}\n> - S3: {s3}\n> - FEAT: 0\n"),
            "triager.json": result(tcost, tsecs, f"Drafts: {drafts} total.", tdenials),
            "run.log": f"[03:00:05] [started] Exploring charter 'customer-bookings'\nexplorer: cost ${ecost:.2f}, {esecs}s, denials 0 (hard 0)\n"
                       f"triager: cost ${tcost:.2f}, {tsecs}s, denials {len(tdenials)} (hard 0)\n"
                       f"[03:02:40] [done] " + (f"{drafts} new draft(s) to review in qa/tickets/{ts}-customer-bookings" if drafts else "No new issues — everything found is already on GitHub") + "\n"})

    def fix(self, issue, ts, cost, secs, rev=0, blocked=None, denials=()):
        name = f"fix-{issue}{f'-rev{rev}' if rev else ''}-{ts}"
        if blocked:
            return self.put(name, {"run.log": f"[10:00:02] FAILED: {blocked}\n", "issue.json": {"number": issue}})
        self.put(name, {"fixer.json": result(cost, secs, "STATUS: READY", denials), "agents.json": {"issue-fixer-trusted": {}},
                        "run.log": f"[10:00:00] worktree ready: .claude/worktrees/fix-{issue} on fix/{issue}-example\n[10:00:02] running issue-fixer on #{issue}\n"
                                   f"fixer: cost ${cost:.2f}, {secs}s, denials {len(denials)}\n--- agent reply ---\nSTATUS: READY\n"
                                   f"[10:01:10] re-running the gate independently\n[10:01:20] VERIFY: PASS (independent)\n[10:01:20] committed abc1234 on fix/{issue}-example (not pushed)\n"})

    def review(self, target, ts, cost, secs, verdict, retry_cost=None, denials=()):
        files = {"reviewer.json": result(cost, secs, f"VERDICT: {verdict}", denials),
                 "review.md": f"## 🤖 Agent review — PR #{target}\n\n**Verdict: {verdict}** — fixture.\n",
                 "pr.json": {"number": target, "headRefName": "fix/0-x", "body": ""}}
        log = (f"[10:05:00] reviewing PR #{target} (fix/example) against issue #1\n[10:05:06] mutation check: PASS: with the fix reverted, the PR's tests FAIL on assertions (Tests  1 failed (1)). The tests prove the fix.\n"
               f"reviewer: cost ${cost:.2f}, {secs}s, denials {len(denials)}\n")
        if retry_cost:
            files["reviewer-retry.json"] = result(retry_cost, 30, f"VERDICT: {verdict}")
            files["bad_citations.txt"] = "src/hooks/useThing.ts:999 (file has 40 lines)\n"
            log += f"[10:06:10] INVALID citations — retrying once with the list:\nreviewer: cost ${retry_cost:.2f}, 30s, denials 0\n[10:06:45] citations fixed on retry\n"
        log += f"[10:06:50] all file:line citations valid\n[10:06:50] NO_POST=1 — not posting. Review at qa/runs/review-{target}-{ts}/review.md\n"
        del files["pr.json"]
        self.put(f"review-{target}-{ts}", files | {"run.log": log})

    def verify(self, pr, issue, ts, verdict="VERIFIED", fail_screens=False, wall=240):
        a, b = 0.50, 0.80
        mm, ss = divmod(wall, 60)
        pr_json = {"state": "OPEN", "headRefName": f"fix/{issue}-example", "body": f"Fixes #{issue}"}
        log = (f"[12:00:00] previews: BASE http://localhost:5273 · PR http://localhost:5274\n[12:00:00] phase A: agent writes the spec (BASE only)\n"
               f"[12:00:40] phase A: ${a:.2f}, 30s, denials 0\n[12:02:00] judge: BASE=fail  PR=pass\n[12:02:00] proof verdict: VERIFIED \n"
               f"[12:02:00] phase B: agent analyses and writes the report\n")
        if fail_screens:
            cmd = "npx playwright screenshot http://localhost:5274/customer/dashboard qa/runs/shot-dashboard.png"
            rep = (f"## 🌐 Browser verification — PR #{pr} (fixes #{issue})\n\n**Verdict: VERIFIED.** The bug assertion fails on BASE and passes on the PR in 3/3 runs.\n\n"
                   "### Exploratory pass\n1. Opened the dashboard on the PR preview\n2. Clicked through to the bookings list\n3. Went back\n\n"
                   "I could not capture screenshots for the exploratory pass: `npx playwright screenshot` was denied by the harness, so this report cites no screenshot files.")
            log += (f"[12:{mm:02d}:{ss:02d}] phase B: ${b:.2f}, 50s, denials 1\n[12:{mm:02d}:{ss:02d}] layer 4: 0 real screenshots cited, 3 exploratory actions\n"
                    f"[12:{mm:02d}:{ss:02d}] FAILED: report cites fewer than 2 real screenshots — Layer 4 not done\n")
            self.put(f"verify-{pr}-{ts}", {"phaseA.json": result(a, 30, "SPEC READY"), "phaseB.json": result(b, 50, rep, [cmd]), "report.md": rep + "\n",
                                           "proof.json": {"proof": "VERIFIED", "why": ""}, "pr.json": pr_json, "agents.json": {"pr-verifier-trusted": {}}, "run.log": log})
        else:
            rep = f"## 🌐 Browser verification — PR #{pr} (fixes #{issue})\n\n**Verdict: {verdict}.** Fixture.\n\n### Exploratory pass\n1. Opened the dashboard\n\nScreenshots: `judge-pr/run1/a.png`, `judge-pr/run2/b.png`"
            log += (f"[12:{mm:02d}:{ss:02d}] phase B: ${b:.2f}, 50s, denials 0\n[12:{mm:02d}:{ss:02d}] layer 4: 2 real screenshots cited, 1 exploratory actions\n"
                    f"[12:{mm:02d}:{ss:02d}] NO_POST — report at qa/runs/verify-{pr}-{ts}/report.md\n[12:{mm:02d}:{ss:02d}] DONE: {verdict}\n")
            self.put(f"verify-{pr}-{ts}", {"phaseA.json": result(a, 30, "SPEC READY"), "phaseB.json": result(b, 50, rep), "report.md": rep + "\n",
                                           "proof.json": {"proof": "VERIFIED", "why": ""}, "pr.json": pr_json, "agents.json": {"pr-verifier-trusted": {}}, "run.log": log})

    def resolve(self, pr, issue, ts, cost):
        self.put(f"resolve-{pr}-{ts}", {"resolver.json": result(cost, 70, "RESOLVED"), "pr.json": {"state": "OPEN", "headRefName": f"fix/{issue}-example", "mergeable": "CONFLICTING"},
                                        "run.log": f"[09:00:00] conflicted: web_torque/frontend/src/a.test.tsx\n[09:00:20] baseline: 6 tests across both sides\nresolver: ${cost:.2f}, 70s, denials 0\n"
                                                   f"[09:01:50] VERIFY: PASS\n[09:01:51] merge commit def5678\n[09:01:55] pushed to fix/{issue}-example\n"})

    def respond(self, pr, issue, ts, cost):
        self.put(f"respond-{pr}-{ts}", {"responder.json": result(cost, 60, "STATUS: READY"), "pr.json": {"state": "OPEN", "headRefName": f"fix/{issue}-example"},
                                        "run.log": f"[14:00:00] feedback: respond · 2 item(s) · round 1 · 0 comment(s) from untrusted authors ignored\n[14:00:05] running review-responder on 2 item(s): F1 F2\n"
                                                   f"responder: cost ${cost:.2f}, 60s, denials 0\n[14:01:20] re-running the gate independently\n[14:01:30] VERIFY: PASS (independent)\n[14:01:31] committed 0a1b2c3\n"})

    def loop(self, issue, ts, pr, revisions):
        self.top(f"loop-{issue}-{ts}.log", f"[10:00:00] fixing #{issue}\n[10:01:20] fixed on fix/{issue}-example (fixer: cost $0.70)\n[10:06:50] review r0: RECOMMEND MERGE  (reviewer: cost $1.00)\n"
                                           f"[10:07:00] final: RECOMMEND MERGE after {revisions} revision(s); browser: NOT RUN\n[10:07:10] DONE: https://github.com/example/Torque/pull/{pr} — RECOMMEND MERGE\n")


def planted(root):
    t = Tree(root)
    # ---- current window (2026-09-13T12:00 → 2026-09-20T12:00)
    t.qa("2026-09-15T0300", 0.80, 60, (1, 1, 0), 0.50, 20, 1)
    t.qa("2026-09-17T0300", 1.00, 80, (1, 1, 1), 0.60, 30, 2, tdenials=["gh issue list --state all --json number,title | python3 -c 'import json'"])
    t.fix(101, "2026-09-15T1000", 0.70, 60)
    t.fix(102, "2026-09-15T1100", 0.90, 80)
    t.fix(102, "2026-09-15T1130", 0.50, 50, rev=1)
    t.fix(103, "2026-09-16T1000", 0, 0, blocked="issue lacks the AFK label")
    t.review("fix-101-r0", "2026-09-15T1005", 1.00, 70, "RECOMMEND MERGE", denials=["cd /tmp/wt && for f in pr.json issue.json; do cat $f; done"])
    t.review("fix-102-r0", "2026-09-15T1105", 0.90, 60, "CHANGES REQUESTED")
    t.review("fix-102-r1", "2026-09-15T1135", 1.10, 75, "RECOMMEND MERGE", retry_cost=0.40)
    t.review("eval-A", "2026-09-16T1500", 0.85, 55, "CHANGES REQUESTED")
    t.verify(201, 101, "2026-09-15T1200", fail_screens=True)        # THE PLANTED PROBLEM: 4 of 5 fail the same way,
    t.verify(201, 101, "2026-09-15T1300", fail_screens=True)        # each after the same denied command
    t.verify(202, 102, "2026-09-16T1200", fail_screens=True)
    t.verify(202, 102, "2026-09-16T1300", fail_screens=True)
    t.verify(201, 101, "2026-09-17T1200")
    t.resolve(201, 101, "2026-09-16T0900", 0.75)
    t.loop(101, "2026-09-15T1000", 201, 0)
    t.loop(102, "2026-09-15T1100", 202, 1)
    # a run kind that did not exist when the parsers were written → generic fallback, agent named by agents.json
    t.put("triage-55-2026-09-16T1600", {"agents.json": {"issue-triager-trusted": {}}, "triage.json": result(0.30, 25, "LABELS: AFK"),
                                        "run.log": "[16:00:00] triaging #55\n[16:00:30] label suggestion saved\n"})
    # malformed directories → counted as unparsed, never a crash
    os.makedirs(os.path.join(t.runs, "garbage-dir"))
    os.makedirs(os.path.join(t.runs, "verify-203-2026-09-18T0900"))
    t.top("orchestrator-2026-09-15T0955.log", "[09:55:00] lock: free\n[09:55:02] running #101 — example\n[10:07:10] #101: PR 201 · verdict RECOMMEND MERGE · $1.70\n"
                                              "[11:00:00] running #102 — example\n[11:40:00] #102: PR 202 · verdict RECOMMEND MERGE · $2.50\n"
                                              "[11:40:02] stop: queue empty — nothing an agent may work on now\n[11:40:02] done: 2 item(s) · 2 ok · $4.20\n")
    json.dump([{"number": 201, "state": "MERGED", "headRefName": "fix/101-example", "body": "Fixes #101", "createdAt": "2026-09-15T06:00:00Z", "mergedAt": "2026-09-18T06:00:00Z"},
               {"number": 202, "state": "OPEN", "headRefName": "fix/102-example", "body": "Fixes #102", "createdAt": "2026-09-15T07:00:00Z", "mergedAt": None},
               {"number": 210, "state": "MERGED", "headRefName": "feat/not-an-agent-pr", "body": "", "createdAt": "2026-09-16T06:00:00Z", "mergedAt": "2026-09-16T08:00:00Z"}],
              open(os.path.join(t.runs, "prs.json"), "w"))
    with open(os.path.join(root, "orchestrator", "history.jsonl"), "w") as h:
        h.write(json.dumps({"at": "2026-09-15T0955", "issue": 101, "ok": True, "pr": "https://github.com/example/Torque/pull/201", "verdict": "RECOMMEND MERGE", "cost": 1.7}) + "\n")
        h.write(json.dumps({"at": "2026-09-15T0955", "issue": 102, "ok": True, "pr": "https://github.com/example/Torque/pull/202", "verdict": "RECOMMEND MERGE", "cost": 2.5}) + "\n")
        h.write("not json — a corrupt line must be skipped\n")
    # ---- previous window (2026-09-06T12:00 → 2026-09-13T12:00): the verifier was healthy
    t.qa("2026-09-09T0300", 0.70, 55, (0, 1, 0), 0.50, 20, 0)
    t.fix(90, "2026-09-08T1000", 0.60, 55)
    t.review("fix-90-r0", "2026-09-08T1005", 1.00, 70, "RECOMMEND MERGE")
    t.verify(190, 90, "2026-09-08T1100")
    t.verify(190, 90, "2026-09-09T1100")
    t.verify(191, 91, "2026-09-10T1100")
    return t


def healthy(root):
    t = Tree(root)
    for week, (d1, d2, d3) in enumerate([("2026-09-08", "2026-09-09", "2026-09-10"), ("2026-09-15", "2026-09-16", "2026-09-17")]):
        n = 300 + week * 10
        t.qa(f"{d1}T0300", 0.80, 60, (0, 1, 1), 0.50, 20, 1)
        t.qa(f"{d3}T0300", 0.80, 60, (0, 1, 0), 0.50, 20, 0)
        for k, day in enumerate((d1, d2, d3)):
            issue, pr = n + k, n + 100 + k
            t.fix(issue, f"{day}T1000", 0.70, 60)
            t.review(f"fix-{issue}-r0", f"{day}T1005", 0.90, 65, "RECOMMEND MERGE")
            t.verify(pr, issue, f"{day}T1200", wall=120)
            t.loop(issue, f"{day}T1000", pr, 0)
        t.resolve(n + 100, n, f"{d2}T0900", 0.75)
        t.respond(n + 101, n + 1, f"{d3}T1400", 0.60)
    json.dump([{"number": 400 + k, "state": "MERGED", "headRefName": f"fix/{300 + k}-example", "body": f"Fixes #{300 + k}",
                "createdAt": f"2026-09-{8 + k:02d}T06:00:00Z", "mergedAt": f"2026-09-{9 + k:02d}T06:00:00Z"} for k in range(3)] +
              [{"number": 410 + k, "state": "MERGED", "headRefName": f"fix/{310 + k}-example", "body": f"Fixes #{310 + k}",
                "createdAt": f"2026-09-{15 + k}T06:00:00Z", "mergedAt": f"2026-09-{16 + k}T06:00:00Z"} for k in range(3)],
              open(os.path.join(t.runs, "prs.json"), "w"))
    return t


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
    planted(os.path.join(out, "planted")); healthy(os.path.join(out, "healthy"))
    print(f"fixtures built in {out}: planted/ healthy/   (analyse with NOW={NOW})")
