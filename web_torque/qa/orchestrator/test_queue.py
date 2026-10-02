"""Rule tests for the orchestrator queue — run: python3 qa/orchestrator/test_queue.py"""
from work_queue import classify

def issue(n, title, labels, body="", created="2026-10-01T00:00:00Z"):
    return {"number": n, "title": title, "labels": [{"name": l} for l in labels], "body": body, "createdAt": created}

def st(rows): return {r["issue"]: (r["status"], r["why"]) for r in rows}

def test_rules():
    issues = [
        issue(1, "[S3] minor", ["bug", "AFK"], created="2026-09-01T00:00:00Z"),
        issue(2, "[S1] urgent", ["bug", "AFK"], created="2026-10-01T00:00:00Z"),
        issue(3, "[S2] needs decision", ["bug", "HITL"]),
        issue(4, "[S2] mislabelled", ["bug", "AFK", "HITL"]),
        issue(5, "[S2] has PR via body", ["bug", "AFK"]),
        issue(6, "[S2] has PR via branch", ["bug", "AFK"]),
        issue(7, "[S2] blocked by open issue", ["bug", "AFK"], body="## Blocked by\n\n- #3 decision\n"),
        issue(8, "[S2] blocker already closed", ["bug", "AFK"], body="## Blocked by\n\n- #99 (closed)\n\n## Notes\n#3 is mentioned here, not a blocker"),
        issue(9, "[S1] failed twice", ["bug", "AFK"]),
        issue(10, "no severity", ["enhancement"]),
    ]
    prs = [{"number": 50, "headRefName": "feature-x", "body": "Fixes #5"},
           {"number": 51, "headRefName": "fix/6-something", "body": ""}]
    state = {"issues": {"9": {"failed_attempts": 2}}}
    rows = classify(issues, prs, state)
    s = st(rows)
    assert s[1][0] == "ready" and s[2][0] == "ready", s
    assert [r["issue"] for r in rows if r["status"] == "ready"] == [2, 8, 1], "order must be S1, S2, S3"
    assert s[3] == ("skip", "HITL — needs a human decision")
    assert s[4][0] == "skip" and "both AFK and HITL" in s[4][1]
    assert s[5] == ("in-review", "PR #50 already open")
    assert s[6] == ("in-review", "PR #51 already open")
    assert s[7] == ("blocked", "blocked by #3")
    assert s[8][0] == "ready", "a closed blocker must not block; a #ref outside '## Blocked by' must be ignored"
    assert s[9] == ("needs-human", "2 failed agent attempts")
    assert s[10] == ("skip", "not labelled AFK")
    print("all 10 queue rules pass")

if __name__ == "__main__":
    test_rules()
