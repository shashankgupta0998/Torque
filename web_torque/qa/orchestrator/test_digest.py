"""Digest tests — run: python3 qa/orchestrator/test_digest.py"""
import datetime as dt
from digest import rank_decisions, pr_status, build

TODAY = dt.date(2026, 10, 2)
def issue(n, title, body="", created="2026-09-30T00:00:00Z", labels=("bug", "HITL")):
    return {"number": n, "title": title, "body": body, "createdAt": created, "labels": [{"name": l} for l in labels]}

def test_rank_by_impact_then_severity_then_age():
    hitl = [issue(59, "[S1] reviews endpoint", created="2026-09-30T00:00:00Z"),
            issue(64, "[S3] where should the guard live", created="2026-10-01T00:00:00Z"),
            issue(70, "[S2] booking cards", created="2026-10-02T00:00:00Z")]
    others = [issue(65, "[S3] remaining sites", body="## Blocked by\n- #64\n", labels=("bug", "AFK"))]
    r = rank_decisions(hitl, hitl + others, TODAY)
    assert [x["issue"] for x in r] == [64, 59, 70], "unblocking work first, then S1 before S2"
    assert r[0]["unblocks"] == [65] and r[1]["age_days"] == 2

def test_pr_status_reads_latest_verdicts():
    pr = {"number": 66, "title": "fix", "mergeable": "MERGEABLE",
          "reviews": [{"body": "## 🤖 Agent review\n**Verdict: CHANGES REQUESTED**"},
                      {"body": "## 🤖 Agent review\n**Verdict: RECOMMEND MERGE**"}],
          "comments": [{"body": "## 🌐 Browser verification\n**Verdict: VERIFIED**"}]}
    s = pr_status(pr)
    assert (s["review"], s["browser"], s["action"]) == ("RECOMMEND MERGE", "VERIFIED", "ready for you to merge")
    assert "not browser-verified" in pr_status({**pr, "comments": []})["action"]
    assert "conflicts" in pr_status({**pr, "mergeable": "CONFLICTING"})["action"]
    bad = {**pr, "comments": [{"body": "## 🌐 Browser verification\n**Verdict: REGRESSION**"}]}
    assert pr_status(bad)["action"] == "needs your review"

def test_build_puts_you_first():
    d = {"date": "2026-10-02", "decisions": [{"issue": 64, "title": "t", "unblocks": [65], "severity": 3, "age_days": 1}],
         "prs": [], "ticket_drafts": 0, "ticket_dir": "", "spent_today": 4.06, "spent_week": 40.1,
         "queue_counts": {"ready": 0}, "activity": [], "guards": [(True, "kill switch: off")], "needs_human": [], "qa_last": None}
    md = build(d)
    assert md.index("Decisions blocking") < md.index("What the agents did"), "waiting-on-you comes first"
    assert "**1 thing(s) waiting on you**" in md and "unblocks #65" in md and "$4.06" in md

if __name__ == "__main__":
    for t in (test_rank_by_impact_then_severity_then_age, test_pr_status_reads_latest_verdicts, test_build_puts_you_first): t()
    print("all digest tests pass (ranking, PR verdicts, layout)")
