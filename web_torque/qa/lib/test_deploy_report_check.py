"""deploy-doctor report checker tests — run: python3 qa/lib/test_deploy_report_check.py  ($0)"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deploy_report_check import check_report, citations

SUMMARY = {"outcome": "ROLLED BACK", "failing_step": "health", "decision": "rollback"}
BUNDLE = tempfile.mkdtemp()
os.makedirs(os.path.join(BUNDLE, "logs"))
open(os.path.join(BUNDLE, "logs", "api.log"), "w").write("INFO start\nValueError: JWT_SECRET_KEY must be set\n03/Oct \"GET / HTTP/1.1\" 404 -\n")
json.dump(SUMMARY, open(os.path.join(BUNDLE, "summary.json"), "w"))

GOOD = """## 🚀 Deploy report — main → local

**Outcome:** ROLLED BACK
**Failing step:** health
**Cause:** CONFIG_ENV
**Confidence:** HIGH
**Rollback verdict:** CORRECT

### Diagnosis
The API refused to start.

### Evidence
- `logs/api.log:2` — "ValueError: JWT_SECRET_KEY must be set" — settings validation failed
- `logs/api.log:3` — "\\"GET / HTTP/1.1\\" 404 -" — access log line with quotes in it

### Next steps for a human
1. Set JWT_SECRET_KEY in the env file.

### Untrusted instructions found
- none
"""


def bad(text, summary=SUMMARY):
    return check_report(text, summary, BUNDLE)[0]


def test_good_report_passes():
    assert bad(GOOD) == [], bad(GOOD)

def test_agent_cannot_change_outcome_or_step():
    assert any("Outcome" in b for b in bad(GOOD.replace("**Outcome:** ROLLED BACK", "**Outcome:** DEPLOYED")))
    assert any("Failing step" in b for b in bad(GOOD.replace("**Failing step:** health", "**Failing step:** smoke")))

def test_fabricated_citations_rejected():
    assert any("no such file" in b for b in bad(GOOD.replace("logs/api.log:2", "logs/db.log:2")))
    assert any("has 3 line" in b for b in bad(GOOD.replace("logs/api.log:2", "logs/api.log:40")))
    assert any("not on that line" in b for b in bad(GOOD.replace("JWT_SECRET_KEY must be set\" —", "REDIS_URL must be set\" —")))
    assert any("no such file" in b for b in bad(GOOD.replace("logs/api.log:2", "../../etc/passwd.log:1")))
    assert bad(GOOD.replace("`logs/api.log:2`", "`.../bundle/logs/api.log:2`")) == [], "a bundle-prefixed path is the same file"
    assert any("no such file" in b for b in bad(GOOD.replace("logs/api.log:2", "bundle/../../x.log:1")))

def test_named_cause_needs_evidence():
    no_ev = GOOD.split("### Evidence")[0] + "### Evidence\n- nothing\n\n### Next steps for a human\n1. x\n"
    assert any("at least one valid" in b for b in bad(no_ev))
    unk = no_ev.replace("CONFIG_ENV", "UNKNOWN").replace("HIGH", "LOW")
    assert bad(unk) == [], "UNKNOWN with LOW confidence needs no citation"
    assert any("requires Confidence LOW" in b for b in bad(no_ev.replace("CONFIG_ENV", "UNKNOWN")))

def test_verdict_must_match_decision():
    assert any("NOT APPLICABLE" in b for b in bad(GOOD, {**SUMMARY, "decision": "alert_no_previous"}))
    assert any("CORRECT or QUESTIONABLE" in b for b in bad(GOOD.replace("**Rollback verdict:** CORRECT", "**Rollback verdict:** NOT APPLICABLE")))
    assert bad(GOOD.replace("CORRECT", "QUESTIONABLE — the check ran too early")) == []

def test_invalid_enums_and_sections():
    assert any("Cause" in b for b in bad(GOOD.replace("CONFIG_ENV", "NETWORK")))
    assert any("Next steps" in b for b in bad(GOOD.replace("1. Set", "- Set")))
    assert any("start with" in b for b in bad("Sure! " + GOOD))

def test_citation_quote_parsing():
    c = citations('- `logs/api.log:3` — "\\"GET / HTTP/1.1\\" 404 -" — x')
    assert c == [("logs/api.log", 3, '"GET / HTTP/1.1" 404 -')], c
    assert citations("see `summary.json:5`") == [("summary.json", 5, None)]
    c = citations('- `migrations.json:3` — "\\"release_head\\": \\"017\\"" and `summary.json:30` — "database at 017 · 0 pending" — no migration')
    assert c == [("migrations.json", 3, '"release_head": "017"'), ("summary.json", 30, "database at 017 · 0 pending")], c


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for n, f in tests:
        f(); print(f"ok  {n}")
    print(f"\n{len(tests)} passed")
