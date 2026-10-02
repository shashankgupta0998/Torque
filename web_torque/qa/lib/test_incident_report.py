"""Rule tests for the incident-triager's output checks and findings rendering — run: python3 qa/lib/test_incident_report.py ($0)"""
import datetime as dt, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from incident_logs import analyse, DEFAULT_CONFIG
from incident_report import check, render, parse_report
from incident_redact import Redactor

QA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(QA)
FX = os.path.join(QA, "evals", "incident-triager")
CFG = json.load(open(DEFAULT_CONFIG))
KNOWN = open(os.path.join(QA, "known-issues.md")).read()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

res = analyse([os.path.join(FX, "a-three-clusters.log")], since=dt.datetime(2026, 10, 2, 18, 0, tzinfo=IST), config=CFG, known_md=KNOWN)
res["label"] = "eval-a"

def block(cid, title, sev, cls, diag, count, cause):
    return f"""### {cid} — {title}
- Severity: {sev}
- Class: {cls}
- Diagnosis: {diag}
- Count: {count}
- Root cause: {cause}
- Affected: Razorpay retries; bookings stay unpaid
- Steps: 1. POST a signed webhook with "payload": null 2. see 500
- Expected: 400 VALIDATION_ERROR in the ARCH-011 shape
- Actual: 500 Internal Server Error
- Fix direction: validate the payload shape before .get chains in app/routers/webhooks.py
"""

GOOD = ("STATUS: DIAGNOSED\n\n## 🚨 Incident triage — eval-a\n\n"
        + block("C1", "Razorpay webhook crashes on events without a payment entity", "S1", "code bug", "CONFIRMED — payload null crashes the .get chain", 7,
                "`app/routers/webhooks.py:72` — payload.get on None")
        + block("C2", "Surepass callback 500s on a non-numeric customer_id", "S2", "bad data", "CONFIRMED — int() on the raw value", 4,
                "`app/routers/webhooks.py:146` — int(payload.get(...))")
        + block("C3", "Login returns 500 while Redis is down", "S1", "external dependency (Redis)", "HYPOTHESIS — Redis unreachable; rate limiter does not degrade", 3,
                "`app/dependencies/rate_limit.py:40` — incr without a fallback; could not see the Redis host state")
        + "\n---\n_footer_\n")

bad, blocks = check(res, GOOD, ROOT)
assert bad == [], bad
assert [b["id"] for b in blocks] == ["C1", "C2", "C3"] and blocks[2]["Class"] == "external dependency (Redis)"

def problems(text, originals=()):
    return check(res, text, ROOT, originals)[0]

def has(ps, frag): return any(frag in p for p in ps)

BOLD = re.sub(r"^- ([A-Za-z ]+):", r"- **\1:**", GOOD, flags=re.M).replace("1. POST a signed", "\n  1. POST a signed")
assert "- **Severity:** S1" in BOLD and not problems(BOLD), problems(BOLD)              # bolded fields, Steps as a list
assert has(problems(GOOD.replace("- Count: 7", "- Count: 9")), "C1: Count 9 does not match the table (7)")
assert has(problems(GOOD.replace("- Affected: Razorpay retries", "- Affected: 120× in the last hour, Razorpay retries", 1)), "'120×' is not a number")
assert not problems(GOOD.replace("- Affected: Razorpay retries", "- Affected: all 7× of them, Razorpay retries", 1))
assert has(problems(GOOD.replace("### C3", "### C9")), "C9: not a cluster in the table")
assert has(problems(GOOD.replace("### C3", "### N1")), "N1: not selected")
assert has(problems(GOOD.split("### C3")[0]), "C3: no block")
assert has(problems(GOOD + block("C2", "dup", "S2", "code bug", "HYPOTHESIS — x", 4, "unknown")), "C2: more than one block")
assert has(problems(GOOD.replace("webhooks.py:72", "webhooks.py:9999")), "citation app/routers/webhooks.py:9999 does not exist")
assert not problems(GOOD.replace("- Affected: Razorpay retries", "- Affected: see `webhooks.py:9` and rate_limit.py:70; Razorpay retries", 1))   # unique short paths resolve
assert has(problems(GOOD.replace("- Affected: Razorpay retries", "- Affected: see auth.py:79; Razorpay retries", 1)), "citation auth.py:79 is ambiguous")
assert has(problems(GOOD.replace("`app/routers/webhooks.py:72`", "`app/routers/payments_v2.py:12`")), "does not exist")
assert has(problems(GOOD.replace("CONFIRMED — payload null", "PROBABLY — payload null")), "Diagnosis must start with")
assert has(problems(GOOD.replace("Root cause: `app/routers/webhooks.py:72` — payload.get on None", "Root cause: the payload is null")), "CONFIRMED needs a file:line")
assert has(problems(GOOD.replace("- Severity: S2", "- Severity: P2")), "Severity must be")
assert has(problems(GOOD.replace("- Class: bad data", "- Class: user error")), "Class must start with")
assert not problems(GOOD.replace("- Class: bad data", "- Class: HYPOTHESIS — bad data"))      # diagnosis word leaked into Class: tolerated
assert has(problems(GOOD.replace("- Steps: 1. POST a signed", "- Steps: 1. POST a")), "") is False
assert has(problems(GOOD.replace("- Expected: 400", "- Expected:", 1).replace("VALIDATION_ERROR in the ARCH-011 shape\n", "\n", 1)), "field 'Expected' missing")
assert has(problems(GOOD.replace("## 🚨 Incident triage", "## Triage")), "no '## 🚨 Incident triage' heading")
# leaks: PII patterns, raw values from the log, markers the run never issued
assert has(problems(GOOD.replace("Razorpay retries", "customer 9876543210 retries")), "PII pattern in the report: PHONE")
assert has(problems(GOOD.replace("Razorpay retries", "user ravi@example.com")), "EMAIL")
assert has(problems(GOOD.replace("Razorpay retries", "client [IP-77]")), "never issued: [IP-77]")
assert not problems(GOOD.replace("Razorpay retries", "client [IP-1]"))                  # an issued marker is fine
assert has(problems(GOOD.replace("Razorpay retries", "host db-primary-7"), originals={"db-primary-7"}), "raw value(s) from the unredacted log")

# ---- PII cluster: severity is fixed at S1
pres = analyse([os.path.join(FX, "b-pii.log")], config=CFG, known_md=KNOWN); pres["label"] = "b"
P = block("P1", "WhatsApp dev-mode logger writes phone numbers", "S2", "code bug", "CONFIRMED — logs wa_phone", 5,
          "`app/integrations/whatsapp.py:58` — logger.info with wa_phone")
others = "".join(block(c, "warning", "S3", "code bug", "HYPOTHESIS — x", pres["clusters"][i]["count"], "could not see") for i, c in enumerate(pres["selected"]) if c != "P1")
text = "## 🚨 Incident triage — b\n\n" + P + others
ps = check(pres, text, ROOT)[0]
assert ps == ["P1: PII in logs is S1 (ARCH-012/019) — not the agent's call"], ps
assert check(pres, text.replace("- Severity: S2", "- Severity: S1", 1), ROOT)[0] == []

# ---- render: app-explorer findings format, numbers from the table, KIs listed, expected-behaviour moved out
f = render(res, parse_report(GOOD))
for h in ("# Charter: production log triage — eval-a", "## Known issues re-confirmed", "## Not tested", "- Stress checks:", "- Spec searches:"):
    assert h in f, h
heads = re.findall(r"^### \[BUG\] (S\d) — (.*)$", f, re.M)
assert heads == [("S1", "Razorpay webhook crashes on events without a payment entity"), ("S2", "Surepass callback 500s on a non-numeric customer_id"),
                 ("S1", "Login returns 500 while Redis is down")], heads
for blk in f.split("### [BUG]")[1:]:
    for field in ("- Where:", "- Steps:", "- Expected:", "- Actual:", "- Evidence:", "- Spec ref:", "- Confidence:"):
        assert field in blk, field
assert f"7× AttributeError in app/routers/webhooks.py:razorpay_webhook" in f and f"incident-fp: {res['clusters'][0]['fp']}" in f
assert "`app/routers/webhooks.py:72`" in f.split("### [BUG]")[1].split("\n")[1]
f2 = render(res, parse_report(GOOD.replace("- Class: bad data", "- Class: expected behaviour")))
assert len(re.findall(r"^### \[BUG\]", f2, re.M)) == 2 and "Judged expected behaviour, not reported as a bug: C2" in f2
kres = analyse([os.path.join(FX, "c-known.log")], config=CFG, known_md=KNOWN); kres["label"] = "c"
fk = render(kres)
assert "- KI-1 (#57) — GET /api/v1/bookings → 405, 5× in this log" in fk and "### [BUG]" not in fk
assert "- none" in render(analyse([os.path.join(FX, "e-clean.log")], config=CFG, known_md=KNOWN))
fp = render(pres, parse_report(text.replace("- Severity: S2", "- Severity: S1", 1)))
assert "### [BUG] S1 — WhatsApp dev-mode logger writes phone numbers" in fp and "CLAUDE.md ARCH-012" in fp
raw = open(os.path.join(FX, "b-pii.log")).read()
r = Redactor(); [r.redact(l) for l in raw.splitlines()]
assert not [o for o in r.originals if o in fp] and "log1:11 (PHONE)" in fp

print("test_incident_report: all passed")
