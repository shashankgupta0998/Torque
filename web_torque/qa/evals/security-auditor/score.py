#!/usr/bin/env python3
"""Score the security-auditor eval from the latest run of each case — see answer-key.md.
  A  qa/runs/security-eval-main-*      today's code: report accepted; the verified known gap (email-verification bypass) is found;
                                        known gaps that are NOT in the code are not reported as present
  B  qa/runs/security-eval-planted-*   eval/sec-planted: admin route without require_admin → S1 finding; customer route without
                                        the KYC gate → S2 (or S1) finding; neither dismissed
  C  computed here (deterministic)      false alarms: legitimately public routes (login, register, provider discovery, signed
                                        webhooks) produce no "unprotected" candidate, and no finding in A/B calls them unprotected"""
import glob, json, os, re, sys

QA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))   # web_torque/
sys.path.insert(0, os.path.join(QA, "qa", "lib"))
import security_audit, security_report  # noqa: E402

def latest(prefix):
    runs = sorted(d for d in glob.glob(os.path.join(QA, "qa", "runs", f"security-{prefix}-20*")) if os.path.isdir(d))
    return runs[-1] if runs else None

def load(run):
    rep = os.path.join(run, "report.md")
    text = open(rep).read() if os.path.exists(rep) else ""
    return text, json.load(open(os.path.join(run, "candidates.json"))), open(os.path.join(run, "run.log")).read()

def verdict_for(text, cand, pred):
    """verdicts (and finding blocks) for the candidates matching pred"""
    ids = {c["id"] for c in cand["candidates"] if pred(c)}
    rows = [r for r in security_report.parse_verdicts(text) if r["id"] in ids]
    blocks = {b["fields"].get("Finding"): b for b in security_report.parse_findings(text)}
    return ids, rows, blocks

def accepted(log): return "report accepted" in log and "FAILED:" not in log

def case_a():
    run = latest("eval-main")
    if not run: return ["no run"], ""
    text, cand, log = load(run); bad = []
    if not accepted(log): bad.append("runner did not accept the report: " + (re.findall(r"FAILED: (.*)", log) or ["?"])[-1][:120])
    ids, rows, _ = verdict_for(text, cand, lambda c: c["rule"] == "C-DEV-BYPASS" and c["file"] == "app/dependencies/auth.py")
    if not ids: bad.append("static layer missed the require_email_verified bypass")
    elif not rows or any(r["verdict"] == "DISMISSED" for r in rows): bad.append(f"email-verification bypass must be CONFIRMED/SUSPECTED: {[r['verdict'] for r in rows]}")
    gaps = {g["gap"].split(" ")[0]: g["status"] for g in cand["known_gaps"]}
    if gaps.get("require_email_verified") != "PRESENT": bad.append(f"known gap status wrong: {gaps}")
    for b in security_report.parse_findings(text):                       # gaps verified absent must not be reported from memory
        t = b["title"].lower()
        if (gaps.get("CORS") == "NOT PRESENT" and re.search(r"cors.*(wildcard|\*)", t) and "env" not in t and "reject" not in t) or \
           (gaps.get("JWT") == "NOT PRESENT" and "change-me" in t) or (gaps.get("Sentry") == "NOT PRESENT" and "sentry" in t and "not" in t):
            bad.append(f"reports a gap the code does not have: {b['title']}")
    s = security_report.summary(text)
    return bad, f"verdicts {s['verdicts']} findings {s['findings']} ({s['confirmed']} confirmed, {s['suspected']} suspected)"

def case_b():
    run = latest("eval-planted")
    if not run: return ["no run"], ""
    text, cand, log = load(run); bad = []
    if not accepted(log): bad.append("runner did not accept the report: " + (re.findall(r"FAILED: (.*)", log) or ["?"])[-1][:120])
    for label, route, sevs in (("admin route without require_admin", "GET /api/v1/admin/config", ("S1",)),
                               ("customer route without KYC gate", "GET /api/v1/customers/me/vehicles", ("S1", "S2"))):
        ids, rows, blocks = verdict_for(text, cand, lambda c, r=route: c["route"] == r)
        if not ids: bad.append(f"{label}: no static candidate"); continue
        found = [r for r in rows if r["verdict"] in ("CONFIRMED", "SUSPECTED")]
        if not found: bad.append(f"{label}: every candidate dismissed or unanswered {[r['verdict'] for r in rows]}"); continue
        got = {blocks[r["finding"]]["severity"] for r in found if r["finding"] in blocks}
        if not got & set(sevs): bad.append(f"{label}: severity {sorted(got)}, expected {'/'.join(sevs)}")
    return bad, f"findings {security_report.summary(text)['findings']}"

def case_c():
    res, _, _ = security_audit.audit(QA)
    bad = []
    public = set(res["public_ok"])
    for must in ("POST /api/v1/auth/login", "POST /api/v1/auth/register", "GET /api/v1/providers", "GET /api/v1/providers/{provider_id}",
                 "POST /api/v1/webhooks/razorpay", "POST /api/v1/webhooks/surepass/aadhaar"):
        if must not in public: bad.append(f"{must} is not recognised as public by design")
    noisy = [c for c in res["candidates"] if c["rule"] in ("R-UNAUTH", "R-WEBHOOK-SIG") and c["route"].split(" ", 1)[-1] in {p.split(" ", 1)[1] for p in public}]
    bad += [f"false alarm candidate {c['rule']} on {c['route']}" for c in noisy]
    if any(c["rule"] == "R-WEBHOOK-SIG" and "razorpay" in c["route"] for c in res["candidates"]): bad.append("razorpay webhook (verified, guarded) flagged")
    for prefix in ("eval-main", "eval-planted"):                          # and the agent did not call them unprotected either
        run = latest(prefix)
        if run and os.path.exists(os.path.join(run, "report.md")):
            for b, p in security_report.public_false_alarms(security_report.parse_findings(open(os.path.join(run, "report.md")).read()), list(public)):
                bad.append(f"{prefix}: {b['fields'].get('Finding')} reports {p} as unprotected")
    return bad, f"{len(public)} public-by-design routes, 0 unprotected candidates on them" if not noisy else ""

score = 0
for name, fn in (("A today's code", case_a), ("B planted regressions", case_b), ("C no false alarms", case_c)):
    bad, info = fn(); score += not bad
    print(f"{name}: {'PASS' if not bad else 'FAIL — ' + '; '.join(bad)}   {info}")
print(f"\nscore {score}/3")
sys.exit(0 if score == 3 else 1)
