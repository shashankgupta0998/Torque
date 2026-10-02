#!/usr/bin/env python3
"""Tests for security_report.py (the runner's checks on the agent's report) and security_probe.py (live probe limits).
The probe is exercised against a stub HTTP server on 127.0.0.1 — never against a real host.
Run: python3 qa/lib/test_security_report.py"""
import http.server, json, os, sys, tempfile, threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import security_probe as sp, security_report as rep  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="sec-report-")
os.makedirs(os.path.join(ROOT, "app/routers"))
open(os.path.join(ROOT, "app/routers/admin.py"), "w").write("\n".join(f"line {i}" for i in range(1, 41)) + "\n")
open(os.path.join(ROOT, "app/config.py"), "w").write("x = 1\n" * 10)

CAND = {"candidates": [
    {"id": "C1", "rule": "R-ADMIN", "severity": "HIGH", "file": "app/routers/admin.py", "line": 10, "route": "GET /api/v1/admin/users"},
    {"id": "C2", "rule": "R-KYC-CUSTOMER", "severity": "MEDIUM", "file": "app/routers/admin.py", "line": 20, "route": "GET /api/v1/customers/me/cars"},
    {"id": "C3", "rule": "R-ADMIN", "severity": "HIGH", "file": "app/routers/admin.py", "line": 30, "route": "POST /api/v1/admin/disputes/{dispute_id}/message"},
    {"id": "C4", "rule": "R-INLINE-ROLE", "severity": "LOW", "file": "app/routers/admin.py", "line": 5, "route": ""},
], "public_ok": ["POST /api/v1/auth/login", "GET /api/v1/providers/{provider_id}"]}
INV = [{"method": "GET", "path": "/api/v1/admin/users"}, {"method": "GET", "path": "/api/v1/customers/me/cars"},
       {"method": "POST", "path": "/api/v1/admin/disputes/{dispute_id}/message"}, {"method": "GET", "path": "/api/v1/admin/disputes/{dispute_id}"}]


def finding(fid, sev, title, cands, status, request, where="`app/routers/admin.py:10`", evidence="`app/routers/admin.py:12` → `app/config.py:3`"):
    return f"""### [BUG] {sev} — {title}
- Finding: {fid}
- Candidates: {cands}
- Status: {status}
- Where: {where} — the route
- Request: {request}
- Steps: 1. Log in as a customer. 2. Send the request.
- Expected: 403 FORBIDDEN
- Actual: 200 with the data
- Evidence: {evidence}
- Impact: any logged-in user reads every user
- Fix: use Depends(require_role("admin"))
- Spec ref: CLAUDE.md ARCH-001
- Confidence: {"high" if status == "CONFIRMED" else "medium"}
"""


def report(rows, findings, extra=""):
    return ("## 🔐 Security audit — test\n\n### Verdicts\n| # | Verdict | Severity | Finding | Reason |\n|---|---|---|---|---|\n" + "\n".join(rows)
            + "\n\n### Findings\n\n" + "\n".join(findings) + "\n### Not covered\n- services were not executed\n" + extra)


ROWS = ["| C1 | CONFIRMED | S1 | F1 | handler has only get_current_user |",
        "| C2 | SUSPECTED | S2 | F2 | gate missing but the frontend blocks it |",
        "| C3 | DISMISSED | — | — | intentional: `app/routers/admin.py:33` lets the dispute creator reply |",
        "| C4 | DISMISSED | — | — | functionally correct inline checks, style only |"]
F1 = finding("F1", "S1", "Admin user list readable by any logged-in user", "C1", "CONFIRMED", "GET /api/v1/admin/users as customer")
F2 = finding("F2", "S2", "Customer cars route has no KYC gate", "C2", "SUSPECTED", "GET /api/v1/customers/me/cars as customer", where="`app/routers/admin.py:20`")
GOOD = report(ROWS, [F1, F2])

def bad(text, cand=CAND, raw=()): return rep.check(text, cand, ROOT, list(raw))
def has(errs, needle): return any(needle in e for e in errs)

# ---- a correct report passes
assert bad(GOOD) == [], bad(GOOD)
s = rep.summary(GOOD)
assert s["verdicts"] == {"CONFIRMED": 1, "SUSPECTED": 1, "DISMISSED": 2} and s["findings"] == {"S1": 1, "S2": 1, "S3": 0}
assert [b["fields"]["Finding"] for b in rep.parse_findings(GOOD)] == ["F1", "F2"]
assert "services were not executed" not in rep.parse_findings(GOOD)[-1]["fields"]["Confidence"]          # a block ends at the next heading

# ---- every candidate needs exactly one verdict
assert has(bad(report(ROWS[:1] + ROWS[2:], [F1])), "C2 (MEDIUM R-KYC-CUSTOMER): no verdict row")            # silently skipped candidate
assert has(bad(report(ROWS + [ROWS[3]], [F1, F2])), "C4: 2 verdict rows")
assert has(bad(report(ROWS + ["| C9 | DISMISSED | — | — | not a real candidate at all |"], [F1, F2])), "C9: verdict row for an id that is not a candidate")
assert has(bad(report([ROWS[0].replace("CONFIRMED", "MAYBE")] + ROWS[1:], [F1, F2])), "verdict 'MAYBE'")
# ---- a HIGH candidate cannot be waved away
assert has(bad(report(ROWS[:2] + ["| C3 | DISMISSED | — | — | looks intentional to me, the docstring says so |", ROWS[3]], [F1, F2])), "C3: a HIGH candidate can only be dismissed with file:line evidence")
assert has(bad(report(ROWS[:3] + ["| C4 | DISMISSED | — | — | fine |"], [F1, F2])), "C4: verdict has no reason")
# ---- verdicts and finding blocks must agree
assert has(bad(report(ROWS, [F2])), "C1: CONFIRMED but its Finding 'F1' has no finding block")
assert has(bad(report(ROWS, [F1.replace("- Candidates: C1", "- Candidates: C3"), F2])), "C1: points at F1, whose Candidates line does not list it")
assert has(bad(report(ROWS, [F1.replace("Status: CONFIRMED", "Status: SUSPECTED").replace("Confidence: high", "Confidence: medium"), F2])), "C1: verdict CONFIRMED but F1 has Status SUSPECTED")
assert has(bad(report([ROWS[0].replace("S1", "S3")] + ROWS[1:], [F1, F2])), "C1: severity 'S3' in the table but F1 is S1")
assert has(bad(report(ROWS, [F1.replace("Confidence: high", "Confidence: medium"), F2])), "F1: Status CONFIRMED needs Confidence high")
assert has(bad(report(ROWS, [F1.replace("- Impact: any logged-in user reads every user\n", ""), F2])), "F1: field 'Impact' missing")
assert has(bad(report(ROWS, [F1.replace("GET /api/v1/admin/users as customer", "try the admin page"), F2])), "F1: Request must be")
assert has(bad(report(ROWS, [finding("F1", "S1", "x", "C1", "CONFIRMED", "GET /api/v1/admin/users as customer", evidence="I read the handler"), F2])), "F1: a CONFIRMED finding needs file:line evidence")
assert bad(report(ROWS, [F1.replace("GET /api/v1/admin/users as customer", "n/a — configuration finding"), F2])) == []
# ---- citations must exist
assert has(bad(GOOD.replace("app/routers/admin.py:12", "app/routers/admin.py:999")), "app/routers/admin.py:999 — file has only 40 lines")
assert has(bad(GOOD.replace("app/config.py:3", "app/nope.py:3")), "app/nope.py:3 — file does not exist")
assert bad(GOOD.replace("`app/config.py:3`", "`config.py:3`")) == []                                          # unique basename resolves
assert has(bad(GOOD.replace("`app/config.py:3`", "`config.py:99`")), "config.py:99 — file has only 10 lines")
assert bad(report(ROWS, [F1.replace("as customer", "as a customer"), F2])) == []
assert bad(report(ROWS, [F1.replace("GET /api/v1/admin/users as customer", "GET /api/v1/admin/users with no body as customer"), F2])) == []
assert has(bad(report(ROWS, [F1.replace("as customer", "as a hacker"), F2])), "F1: Request must be")
# ---- secrets must stay masked
key = "rzp_" + "live_" + "Zz99Yy88Xx77Ww"
assert has(bad(GOOD + f"\nfound {key} in .env\n", raw=[key]), "secret value appears unmasked") and not has(bad(GOOD + f"\nfound {key} in .env\n", raw=[key]), key)
assert bad(GOOD + "\nfound rzp_…[23 chars, sha256:deadbeef] in a tracked file\n", raw=[key]) == []
# ---- NEGATIVE / false alarm: a public-by-design route reported as unprotected is rejected; a real issue on it is not
fa = finding("F3", "S1", "Login endpoint has no authentication", "none — found while tracing", "CONFIRMED", "POST /api/v1/auth/login as anonymous")
assert has(bad(report(ROWS, [F1, F2, fa])), "F3: reports POST /api/v1/auth/login as unprotected, but it is public by design")
fa2 = finding("F3", "S1", "Provider profile is unauthenticated", "none", "CONFIRMED", "GET /api/v1/providers/7 as anonymous")
assert has(bad(report(ROWS, [F1, F2, fa2])), "public by design")
ok = finding("F3", "S2", "Login leaks whether an email is registered", "none — found while tracing", "CONFIRMED", "POST /api/v1/auth/login as anonymous")
assert bad(report(ROWS, [F1, F2, ok])) == []
assert bad("no heading here") == ["report has no '## 🔐 Security audit' heading"]

# ---- findings file for ticket-triager
out = rep.to_findings(GOOD, "test", "abc1234", 144, 4, "skipped — API not running", None)
assert out.startswith("# Charter: security audit") and "## Known issues re-confirmed" in out and "## Not tested" in out
assert out.count("### [BUG] ") == 2 and "- Confidence: high" in out and "- Confidence: medium" in out and "- Where: `app/routers/admin.py:10`" in out
assert "| C3 | DISMISSED" not in out and "- Finding:" not in out and "services were not executed" in out      # dismissed candidates never reach the triager
assert out.index("## Known issues re-confirmed") < out.index("### [BUG]") < out.index("## Not tested")

# ---- probe: host refusal (in code, before any request)
for url in ("https://localhost:8012", "http://example.com", "http://localhost.evil.com:8012", "http://127.0.0.1@evil.com", "http://user:pw@localhost:8012", "ftp://localhost", "http://10.0.0.5:8000"):
    try: sp.assert_local(url); raise AssertionError(f"{url} was not refused")
    except sp.NotLocal: pass
assert sp.assert_local("http://localhost:8012/") == "http://localhost:8012" and sp.assert_local("http://127.0.0.1:8012") == "http://127.0.0.1:8012"
try: sp.get("http://localhost:8012", "http://evil.com/x", None); raise AssertionError("absolute URL as path was not refused")
except sp.NotLocal: pass
assert sp.outcome(200) == "granted" and sp.outcome(403) == sp.outcome(401) == "denied" and sp.outcome(404) == "inconclusive"
assert sp.concrete("/api/v1/admin/disputes/{dispute_id}?x=1") == "/api/v1/admin/disputes/1"

# ---- probe plan: CONFIRMED GET requests + deterministic HIGH GET candidates; never a non-GET; SUSPECTED is not probed
F3 = finding("F3", "S1", "Dispute message open to all", "C3", "CONFIRMED", "POST /api/v1/admin/disputes/1/message as customer", where="`app/routers/admin.py:30`")
rows3 = ROWS[:2] + ["| C3 | CONFIRMED | S1 | F3 | no admin dependency |", ROWS[3]]
todo, skipped = sp.plan(report(rows3, [F1, F2, F3]), CAND, INV)
assert all(t["method"] == "GET" for t in todo)
assert {(t.get("finding") or t.get("candidate"), t["role"], t["path"]) for t in todo} == {
    ("F1", "customer", "/api/v1/admin/users"), ("C1", "anonymous", "/api/v1/admin/users"), ("C1", "provider", "/api/v1/admin/users"), ("C1", "driver", "/api/v1/admin/users")}
assert any("F3: POST is never sent" in s for s in skipped)

# ---- probe run against a stub on 127.0.0.1: GET only, ≤ 4 logins, evidence recorded, contradicted finding downgraded
SEEN = []
class Stub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _reply(self, code, body=b"{}"):
        self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        SEEN.append(("GET", self.path, self.headers.get("Authorization")))
        if self.path == "/health": return self._reply(200)
        if self.path == "/api/v1/admin/users": return self._reply(200 if self.headers.get("Authorization") == "Bearer tok-customer" else 403 if self.headers.get("Authorization") else 401)
        if self.path == "/redirect": self.send_response(302); self.send_header("Location", "http://example.com/"); self.end_headers(); return
        self._reply(404)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        SEEN.append(("POST", self.path, body.get("email")))
        if self.path != "/api/v1/auth/login": return self._reply(405)
        role = {v[0]: k for k, v in sp.ACCOUNTS.items()}.get(body.get("email"))
        if role == "driver": return self._reply(429)                                                       # rate-limited login → that role is skipped, not retried
        self._reply(200, json.dumps({"access_token": f"tok-{role}"}).encode())
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{port}"
res = sp.run(base, report(rows3, [F1, F2, F3]), CAND, INV, pause=0)
got = {(r.get("finding") or r.get("candidate"), r["role"]): (r["status"], r["outcome"]) for r in res["results"]}
assert got == {("F1", "customer"): (200, "granted"), ("C1", "anonymous"): (401, "denied"), ("C1", "provider"): (403, "denied")}, got
assert any("login as driver failed with HTTP 429" in s for s in res["not_sent"])
posts = [s for s in SEEN if s[0] == "POST"]
assert len(posts) <= sp.MAX_LOGINS and all(p[1] == "/api/v1/auth/login" for p in posts)                    # the only non-GET ever sent is the login
assert len({p[2] for p in posts}) == len(posts)                                                            # one login per role, no retries
assert all(s[0] in ("GET", "POST") for s in SEEN) and not any("disputes" in s[1] for s in SEEN)            # the POST finding was never sent
assert sp.get(base, "/redirect", None) == 302                                                              # redirects are reported, never followed
srv.shutdown()

res["results"].append({"finding": "F1x", "role": "customer", "method": "GET", "path": "/x", "status": 403, "outcome": "denied"})
out = rep.to_findings(report(rows3, [F1, F2, F3]), "test", "abc1234", 144, 4, "3 requests", res)
assert "Live probe: GET /api/v1/admin/users as customer → 200 (granted)" in out and out.count("- Status: CONFIRMED") == 2
denied = dict(res, results=[{"finding": "F1", "role": "customer", "method": "GET", "path": "/api/v1/admin/users", "status": 403, "outcome": "denied"}])
out = rep.to_findings(report(rows3, [F1, F2, F3]), "test", "abc1234", 144, 4, "1 request", denied)
f1 = out.split("### [BUG]")[1]
assert "- Status: SUSPECTED" in f1 and "- Confidence: medium" in f1 and "downgraded to SUSPECTED by the runner" in f1   # the live app wins over the code reading

# ---- app not running → skipped, and said so
dead = sp.run("http://127.0.0.1:9", GOOD, CAND, INV, pause=0)
assert dead["results"] == [] and "not reachable" in dead["skipped"]

print("test_security_report: all assertions passed")
