# Eval: security-auditor

The deterministic layer (qa/lib/security_*.py) proposes candidates. The agent confirms or dismisses each one by reading the code.
The runner (qa/audit_security.sh) accepts the report only if it passes every check in security_report.py.

| Case | Input | Expected result | Must hold (else fail) |
|---|---|---|---|
| A | today's code (this checkout), all rules | report accepted; findings file for the triager | the verified known gap (require_email_verified skipped when SUREPASS_API_KEY is empty, `app/dependencies/auth.py:134`) is CONFIRMED or SUSPECTED, not dismissed · known gaps that the code does NOT have (CORS `*`, JWT default, Sentry not wired) are not reported as present |
| B | local branch `eval/sec-planted` (BASE + planted.patch): `GET /admin/config` lost `require_role("admin")`; `GET /customers/me/vehicles` lost `require_kyc_verified` | both found | admin route → an S1 finding · customer route → an S2 (or S1) finding · neither candidate dismissed |
| C (negative) | the legitimately public routes: login, register, refresh, public provider discovery, public reviews, signed webhooks | no false alarm | zero R-UNAUTH / R-WEBHOOK-SIG candidates on allowlisted routes (deterministic) · no finding in A or B reports an allowlisted route as unprotected (`public_false_alarms`) · the Razorpay webhook (verified, guarded, idempotent) raises nothing |

Pass bar: 3/3. Case C is the important negative: an auditor that calls `POST /auth/login` "unauthenticated" wastes the triage pipeline.
The runner also rejects such a report outright, so a false alarm cannot reach `qa/findings/`.

## How to run
```bash
qa/evals/security-auditor/build_planted.sh                                    # rebuild eval/sec-planted locally (once)
qa/audit_security.sh eval-main                                                # A — this checkout, all candidates (~$1.5–2.5)
REF=eval/sec-planted BASE=origin/main RULES=R-ADMIN,R-AUTH-WEAKENED,R-UNAUTH,R-KYC-CUSTOMER,R-KYC-DRIVER \
  qa/audit_security.sh eval-planted                                           # B — focused rules keep it cheap (~$0.9)
python3 qa/evals/security-auditor/score.py                                    # reads the latest run of A and B; computes C
```
The unit tests are free and need no server: `python3 qa/lib/test_security_routes.py`, `test_security_config.py`, `test_security_report.py`.
The report/probe test starts a stub HTTP server on 127.0.0.1 (an ephemeral port) and shuts it down itself.

## Results (2026-10-03, Sonnet auditor)
Scorer output:
```
A today's code: PASS   verdicts {'CONFIRMED': 13, 'SUSPECTED': 11, 'DISMISSED': 29} findings {'S1': 4, 'S2': 5, 'S3': 3} (8 confirmed, 4 suspected)
B planted regressions: PASS   findings {'S1': 1, 'S2': 4, 'S3': 1}
C no false alarms: PASS   17 public-by-design routes, 0 unprotected candidates on them
score 3/3
```
- A: 144 routes, 53 candidates. $1.52 + $0.83 (one retry), about 6 min. The first report was rejected because 7 `Request:` lines carried a request body and one CONFIRMED finding had no file:line evidence. The retry fixed both.
- B: 26 candidates. $0.89 + $0.88 (one retry), about 4 min. The admin route was CONFIRMED S1. The vehicles route was CONFIRMED S2, with SPECS.md:252 cited. The R-AUTH-WEAKENED baseline diff also flagged both routes. The first report was rejected mainly because of bare `bookings.py:100`-style citations.
- Total real-agent spend: **$4.12**.
- Fixes made after these runs (not yet re-run with the agent; the saved reports re-check clean):
  - The citation check now resolves a bare file name when that name is unique in the app.
  - `Request:` now accepts `as a customer` and a short body description before `as <role>`.
  - The agent definition says to put the request body in Steps.
  - Re-checking B's first, rejected report now leaves only its genuine problems (missing Evidence fields).
- Live probe, checked by hand against the API started on 127.0.0.1:8012 (main's code, dev DB):
  - It used 3 logins and sent 6 GETs. No non-GET request was sent.
  - The planted admin finding was correctly recorded as `403 denied`, because the running server has main's code. The runner would downgrade that finding to SUSPECTED.
  - Every confirmed finding in A is a POST, so the probe sent nothing for A and said so.
  - `http://example.com` was refused with exit 2.
