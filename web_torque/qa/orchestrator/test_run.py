"""Run-loop tests with fakes — run: python3 qa/orchestrator/test_run.py  (no GitHub, no agents, $0)"""
from run import orchestrate
from work_queue import classify

def issue(n, sev, labels=("bug", "AFK")):
    return {"number": n, "title": f"[S{sev}] issue {n}", "labels": [{"name": l} for l in labels], "body": "",
            "createdAt": f"2026-09-{10+n:02d}T00:00:00Z"}

ISSUES = [issue(1, 3), issue(2, 1), issue(3, 2), issue(4, 2, ("bug", "HITL"))]

class World:
    """Fake GitHub + fixer + guards. The queue is re-classified each time, so attempts and new PRs matter."""
    def __init__(self, fail=(), cost=5.0, cap=100.0, stop_after=None):
        self.prs, self.calls, self.spent, self.logs = [], [], 0.0, []
        self.fail, self.cost, self.cap, self.stop_after = set(fail), cost, cap, stop_after
    def queue(self, state):
        return lambda: classify(ISSUES, self.prs, state)
    def fixer(self, n):
        self.calls.append(n); self.spent += self.cost
        if n in self.fail:
            return {"ok": False, "cost": self.cost}
        self.prs.append({"number": 100 + n, "headRefName": f"fix/{n}-x", "body": f"Fixes #{n}"})
        return {"ok": True, "pr": f"#{100+n}", "verdict": "RECOMMEND MERGE", "cost": self.cost}
    def guards(self):
        g = [(self.spent + self.cost <= self.cap, f"budget ${self.spent:.0f}/{self.cap:.0f}")]
        if self.stop_after is not None and len(self.calls) >= self.stop_after:
            g.append((False, "kill switch: qa/STOP exists"))
        return g
    def run(self, state, max_items=10, dry=False, conflicts=(), resolve_fails=(), feedback=(), respond_fails=()):
        self.conflicts, self.resolved = list(conflicts), []
        def conflicts_fn(): return [n for n in self.conflicts if n not in self.resolved]
        def resolver(n):
            self.calls.append(f"pr-{n}"); self.spent += 1
            if n in resolve_fails: return {"ok": False, "cost": 1}
            self.resolved.append(n); return {"ok": True, "cost": 1}
        self.answered = []
        def responses_fn(): return [n for n in feedback if n not in self.answered]
        def responder(n):
            self.calls.append(f"resp-{n}"); self.spent += 1
            if n in respond_fails: return {"ok": False, "cost": 1}
            self.answered.append(n); return {"ok": True, "verdict": "RECOMMEND MERGE", "cost": 1}
        return orchestrate(self.queue(state), self.fixer, self.guards, state, max_items, dry, self.logs.append,
                           conflicts_fn=conflicts_fn, resolver_fn=resolver, responses_fn=responses_fn, responder_fn=responder)

def test_severity_order_and_success():
    w, st = World(), {}
    res = w.run(st)
    assert w.calls == [2, 3, 1], f"S1, S2, S3 order; HITL #4 never touched: {w.calls}"
    assert all(r["ok"] for r in res) and "queue empty" in w.logs[-1]

def test_failure_then_needs_human_across_runs():
    w, st = World(fail={2}), {}
    w.run(st)                                  # run 1: #2 fails once, others succeed
    assert st["issues"]["2"]["failed_attempts"] == 1
    assert w.calls.count(2) == 1, "a failed issue is not retried within the same run"
    w.run(st)                                  # run 2: #2 retried, fails again
    assert st["issues"]["2"]["failed_attempts"] == 2
    w.run(st)                                  # run 3: #2 now needs-human → never called again
    assert w.calls.count(2) == 2
    assert [r for r in classify(ISSUES, w.prs, st) if r["issue"] == 2][0]["status"] == "needs-human"

def test_budget_stops_before_starting():
    w = World(cost=6, cap=15)
    w.run({})
    assert len(w.calls) == 2 and w.spent == 12, "third $6 item would exceed $15 → not started"
    assert "budget" in w.logs[-1]

def test_kill_switch_mid_run():
    w = World(stop_after=1)
    w.run({})
    assert w.calls == [2] and "kill switch" in w.logs[-1]

def test_max_items():
    w = World()
    w.run({}, max_items=1)
    assert w.calls == [2] and "max 1" in w.logs[-1]

def test_dry_run_starts_nothing():
    w, st = World(), {}
    res = w.run(st, max_items=5, dry=True)
    assert w.calls == [] and st == {} and [r["issue"] for r in res] == [2, 3, 1]

def test_conflicts_resolved_before_new_work():
    w = World()
    w.run({}, conflicts=[62])
    assert w.calls[0] == "pr-62" and w.calls[1:] == [2, 3, 1], f"unblock first, then queue: {w.calls}"

def test_failed_resolution_gives_up_after_max_attempts():
    w, st = World(), {}
    w.run(st, conflicts=[62], resolve_fails={62})
    w.run(st, conflicts=[62], resolve_fails={62})
    w.run(st, conflicts=[62], resolve_fails={62})
    assert w.calls.count("pr-62") == 2, "2 failed resolutions → left for a human, never retried"
    assert st["issues"]["pr-62"]["failed_attempts"] == 2

def test_feedback_answered_after_conflicts_before_new_work():
    w = World()
    res = w.run({}, conflicts=[62], feedback=[70])
    assert w.calls == ["pr-62", "resp-70", 2, 3, 1], f"unblock, then finish open PRs, then new issues: {w.calls}"
    assert res[1] == {"pr": 70, "action": "respond", "ok": True, "verdict": "RECOMMEND MERGE", "cost": 1, "failed_attempts": 0}

def test_failed_response_not_retried_in_run_and_gives_up_after_max_attempts():
    w, st = World(), {}
    w.run(st, feedback=[70], respond_fails={70})
    assert w.calls.count("resp-70") == 1 and w.calls[1:] == [2, 3, 1], "one try per run; new work still proceeds"
    w.run(st, feedback=[70], respond_fails={70})
    w.run(st, feedback=[70], respond_fails={70})
    assert w.calls.count("resp-70") == 2 and st["issues"]["resp-70"]["failed_attempts"] == 2, "then left for a human"

def test_dry_run_lists_feedback_but_answers_nothing():
    w, st = World(), {}
    res = w.run(st, max_items=2, dry=True, feedback=[70])
    assert w.calls == [] and st == {} and res[0] == {"pr": 70, "action": "respond", "dry_run": True}

if __name__ == "__main__":
    tests = [t for n, t in sorted(globals().items()) if n.startswith("test_")]
    for t in tests: t()
    print(f"all {len(tests)} run-loop scenarios pass")
