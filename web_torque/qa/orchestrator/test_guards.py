"""Guardrail tests — run: python3 qa/orchestrator/test_guards.py"""
import datetime as dt
from guards import api_decision, budget_decision, lock_decision, pr_cap_decision, record_attempt, sum_costs

NOW = dt.datetime(2026, 10, 2, 4, 0, 0)

def test_budget():
    assert budget_decision(0, 6, 15)[0] is True
    assert budget_decision(9, 6, 15)[0] is True          # exactly fits
    ok, why = budget_decision(9.5, 6, 15)
    assert ok is False and "cap" in why                    # would exceed → don't START
    assert "room for ~2" in budget_decision(1, 6, 15)[1]

def test_lock():
    assert lock_decision(None, NOW, False, 180)[0] == "acquire"
    live = {"pid": 123, "started": "2026-10-02T03:30:00"}
    assert lock_decision(live, NOW, True, 180)[0] == "refuse"              # someone is running
    assert lock_decision(live, NOW, False, 180)[0] == "steal"              # crashed run left a lock
    hung = {"pid": 123, "started": "2026-10-01T22:00:00"}
    action, why = lock_decision(hung, NOW, True, 180)
    assert action == "steal" and "hung" in why                             # alive but 6 h old

def test_pr_cap():
    assert pr_cap_decision(4, 5)[0] is True
    assert pr_cap_decision(5, 5)[0] is False

def test_attempts():
    st = {}
    assert record_attempt(st, 57, ok=False) == 1
    assert record_attempt(st, 57, ok=False) == 2       # → work_queue marks needs-human at max_attempts=2
    assert record_attempt(st, 57, ok=True) == 0        # success resets
    assert st["issues"]["57"]["last_result"] == "ok"

def test_api():
    assert api_decision(False, True)[0] is False
    assert api_decision(True, False) == (True, "app: API up (dev frontend :5173 down — previews still work)")

def test_costs():
    d1, d2 = dt.date(2026, 10, 1), dt.date(2026, 10, 2)
    assert sum_costs([(d1, 1.5), (d2, 0.75), (d2, 1.0)], d2) == 1.75

if __name__ == "__main__":
    for t in (test_budget, test_lock, test_pr_cap, test_attempts, test_api, test_costs): t()
    print("all guard tests pass (budget, lock incl. dead + hung, PR cap, attempts, cost sum)")
