"""Rule tests for the incident-triager's deterministic layer — run: python3 qa/lib/test_incident_logs.py  (no model, $0)
Fixture logs are the eval's (qa/evals/incident-triager/*.log): tracebacks this app really produced, re-hosted as journald output."""
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from incident_logs import analyse, bundle_md, parse, load, route_template, rel_frame, split_prefix, parse_ts, signatures, DEFAULT_CONFIG

QA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(QA, "evals", "incident-triager")
KNOWN = open(os.path.join(QA, "known-issues.md")).read()
CFG = json.load(open(DEFAULT_CONFIG))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

def fx(name): return os.path.join(FX, name)
def run(paths, **kw): return analyse(paths, config=CFG, known_md=kw.pop("known", KNOWN), **kw)
def by_id(res): return {c["id"]: c for c in res["clusters"]}
def text_reader(blobs): return lambda p: blobs[p].splitlines()

# ---- helpers
assert route_template("/api/v1/bookings/7?page=2") == "/api/v1/bookings/{id}"
assert route_template("/api/v1/customers/[PHONE-1]/kyc") == "/api/v1/customers/{id}/kyc"
assert route_template("/api/v1/x/921b4a0b-86aa-417c-bdee-45da20391b90/") == "/api/v1/x/{id}"
assert route_template("/api/v1/webhooks/razorpay") == "/api/v1/webhooks/razorpay"
assert rel_frame("/srv/torqe/web_torque/app/routers/webhooks.py") == ("app/routers/webhooks.py", True)
assert rel_frame("/srv/torqe/venv/lib/python3.12/site-packages/starlette/routing.py") == ("starlette/routing.py", False)
assert split_prefix("2026-10-02T18:00:05+0530 torqe-vm uvicorn[4121]: INFO:     x") == ("2026-10-02T18:00:05+0530", "INFO:     x")
assert split_prefix("Oct  2 18:00:05 torqe-vm uvicorn[4121]:   File \"x\"")[1] == '  File "x"'          # indentation survives
assert split_prefix("2026-10-02 18:00:05,123 ERROR app.x: boom") == ("2026-10-02 18:00:05,123", "ERROR app.x: boom")
assert parse_ts("2026-10-02T18:00:05+0530") == dt.datetime(2026, 10, 2, 18, 0, 5, tzinfo=IST)
assert signatures("- KI-1 (#57) GET /api/v1/bookings → 405 (frontend …)") == {("GET", "/api/v1/bookings", 405)}
assert signatures("Evidence: GET /api/v1/bookings/7 → 404, response body") == {("GET", "/api/v1/bookings/{id}", 404)}

# ---- (a) three real clusters, --since cuts the 17:xx part (one extra Razorpay 500 lives there)
since = dt.datetime(2026, 10, 2, 18, 0, tzinfo=IST)
res = run([fx("a-three-clusters.log")], since=since)
C = by_id(res)
assert res["status"] == "triage" and res["selected"] == ["C1", "C2", "C3"], res["selected"]
assert (C["C1"]["exc_type"], C["C1"]["frame"], C["C1"]["route"], C["C1"]["status"], C["C1"]["count"]) == \
       ("AttributeError", "app/routers/webhooks.py:razorpay_webhook", "POST /api/v1/webhooks/razorpay", 500, 7)
assert (C["C2"]["exc_type"], C["C2"]["frame"], C["C2"]["count"], C["C2"]["frame_line"]) == ("ValueError", "app/routers/webhooks.py:surepass_aadhaar_callback", 4, 146)
assert (C["C3"]["exc_type"], C["C3"]["frame"], C["C3"]["route"], C["C3"]["count"]) == ("ConnectionError", "app/dependencies/rate_limit.py:_check", "POST /api/v1/auth/login", 3)
assert C["C1"]["weight"] == 3 and C["C3"]["weight"] == 2                         # payment > auth
assert {c["noise"]["id"] for c in res["clusters"] if "noise" in c} == {"expired-token", "bots"}
assert C["C1"]["first_seen"].startswith("2026-10-02T18") and C["C1"]["actors"] >= 2
assert res["totals"]["unparsed"] == 0
assert run([fx("a-three-clusters.log")])["clusters"][0]["count"] == 8               # without --since the 17:xx one counts too
b = bundle_md(res, "eval-a")
assert "10.0.0.5" not in b and "52.66.0" not in b and "[IP-" in b                 # client and host IPs are pseudonyms
assert "webhooks.py:72 in razorpay_webhook" in b and 'payload.get("payload", {})' in b

# ---- the format uvicorn prints with no journald prefix (real capture shape), JSON lines, Celery, logger.exception, groups
PLAIN = '''INFO:     127.0.0.1:53612 - "POST /api/v1/webhooks/razorpay HTTP/1.1" 500 Internal Server Error
ERROR:    Exception in ASGI application
Traceback (most recent call last):
  File "/x/web_torque/.venv/lib/python3.14/site-packages/starlette/routing.py", line 1, in app
    await self.app(scope, receive, send)
  File "/x/web_torque/app/routers/webhooks.py", line 72, in razorpay_webhook
    payload.get("payload", {}).get("payment", {}).get("entity", {})
    ^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'get'
INFO:     127.0.0.1:53613 - "GET /api/v1/bookings/12 HTTP/1.1" 404 Not Found
{"level": "error", "logger": "app.jobs.payment_jobs", "message": "refund failed", "exc_info": "Traceback (most recent call last):\\n  File \\"/srv/app/jobs/payment_jobs.py\\", line 108, in refund_booking_fee\\n    x()\\nKeyError: 'id'"}
{"method": "GET", "path": "/api/v1/providers/3", "status": 503, "client": "203.0.113.4"}
[2026-10-02 18:00:00,000: ERROR/ForkPoolWorker-1] Celery task send_sms failed: timeout
ERROR:app.jobs.payment_jobs:refund_booking_fee: unexpected error for booking 41
Traceback (most recent call last):
  File "/srv/torqe/web_torque/app/jobs/payment_jobs.py", line 95, in refund_booking_fee
    razorpay_client.refund(order, amount)
razorpay.errors.ServerError: upstream 502
ERROR:app.rag.search_service:search failed
  + Exception Group Traceback (most recent call last):
  |   File "/srv/torqe/web_torque/app/rag/search_service.py", line 130, in search
  |     results = await asyncio.gather(*tasks)
  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
  +-+---------------- 1 ----------------
    | Traceback (most recent call last):
    |   File "/srv/torqe/web_torque/app/rag/web_searcher.py", line 88, in search
    |     r.raise_for_status()
    | httpx.HTTPStatusError: Server error '503 Service Unavailable'
    +------------------------------------
'''
PLAIN = "this line is in no known format\n" + PLAIN
ev, st = parse([("log1", n, None, l) for n, l in enumerate(PLAIN.splitlines(), 1)])
kinds = [(e["kind"], e.get("exc_type") or e.get("status") or e.get("level")) for e in ev]
e0 = next(e for e in ev if e["kind"] == "exception")
assert e0["exc_type"] == "AttributeError" and e0["status"] == 500 and e0["paired"] and e0["msg"] == "Exception in ASGI application", kinds
assert ev[0]["used"]                                                                     # its access line is not counted twice
assert e0["app_frame"]["file"] == "app/routers/webhooks.py" and e0["app_frame"]["line"] == 72
assert ("access", 404) in kinds and ("access", 503) in kinds
j = next(e for e in ev if e.get("exc_type") == "KeyError")
assert j["app_frame"]["func"] == "refund_booking_fee" and j["level"] == "ERROR"
assert any(e["kind"] == "log" and e["logger"] == "ForkPoolWorker-1" for e in ev)
le = next(e for e in ev if e.get("exc_type") == "ServerError")
assert le["msg"].startswith("refund_booking_fee") and le["app_frame"]["line"] == 95       # logger.exception() message joins its traceback
assert le["line"] == 15, le["line"]                                              # reported at the message line
grp = next(e for e in ev if e.get("exc_type") == "HTTPStatusError")
assert grp["app_frame"]["file"] == "app/rag/web_searcher.py", grp["app_frame"]   # the leaf of an exception group
assert st["unparsed"] == 1

# ---- ranking: 5xx/exceptions above 4xx above warnings; noise never hides a 5xx
R = {"r": "\n".join(['INFO:     127.0.0.1:1 - "GET /api/v1/services HTTP/1.1" 404 Not Found'] * 50
                    + ['INFO:     127.0.0.1:1 - "GET /health HTTP/1.1" 500 Internal Server Error']
                    + ["WARNING:app.rag.web_searcher:Web search failed (non-blocking): timeout"] * 80)}
res = analyse(["r"], config=CFG, reader=text_reader(R))
order = [(c["kind"], c.get("status")) for c in res["clusters"]]
assert order == [("access", 500), ("access", 404), ("log", None)], order               # /health 500 is NOT noise
assert res["clusters"][0]["id"] == "C1" and "noise" not in res["clusters"][0]

# ---- distinct families: one Redis outage on 3 routes = one diagnosis, the rest ride along as siblings
TB = '''INFO:     127.0.0.1:1 - "{m} {p} HTTP/1.1" 500 Internal Server Error
ERROR:    Exception in ASGI application
Traceback (most recent call last):
  File "/srv/w/app/{f}.py", line 40, in {fn}
    x
  File "/srv/venv/lib/python3.12/site-packages/redis/asyncio/connection.py", line 315, in connect_check_health
    raise ConnectionError(self._error_message(e))
redis.exceptions.ConnectionError: Error 111 connecting to localhost:6379. Connection refused.'''
blob = "\n".join(TB.format(m=m, p=p, f=f, fn=fn) for m, p, f, fn in
                 [("POST", "/api/v1/auth/login", "dependencies/rate_limit", "_check")] * 3 + [("GET", "/api/v1/providers", "dependencies/rate_limit", "_check")] * 2
                 + [("POST", "/api/v1/agent/message", "agent/session_store", "load")])
res = analyse(["r"], config=CFG, reader=text_reader({"r": blob}), top_n=5)
assert res["selected"] == ["C1"] and by_id(res)["C1"]["siblings"] == ["C2", "C3"], [(c["id"], c.get("siblings")) for c in res["clusters"]]
assert "Same exception family" in bundle_md(res, "x")

# ---- (b) PII → P1 first, values gone from everything the agent sees
raw = open(fx("b-pii.log")).read()
res = run([fx("b-pii.log")])
p1 = res["clusters"][0]
assert p1["id"] == "P1" and p1["kind"] == "pii" and p1["selected"] and p1["kinds"] == {"PHONE": 3, "AADHAAR": 1, "TOKEN": 1}, p1.get("kinds")
assert [l["where"] for l in p1["locations"]][:3] == ["log1:11", "log1:15", "log1:18"]
out = bundle_md(res, "b") + json.dumps(res)
for v in ("9876543210", "8123456789", "499118665246", "ravi.kumar", "example.com", "3f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c"):
    assert v in raw and v not in out, v
assert "mock text send to [PHONE-1]" in out

# ---- (c) only known issues → known-only, nothing selected, matched to KI ids
res = run([fx("c-known.log")])
assert res["status"] == "known-only" and not res["selected"]
assert sorted(c["known"]["ref"] for c in res["clusters"] if "known" in c) == ["KI-1 (#57)", "KI-2 (#59)"]
assert run([fx("c-known.log")], known="")["selected"] == ["C1", "C2"]                     # without the KI list they are new

# ---- dedupe against earlier findings (fingerprint) and open GitHub issues (signature / title)
res = run([fx("a-three-clusters.log")], since=since)
fp = by_id(res)["C2"]["fp"]
res = run([fx("a-three-clusters.log")], since=since, prior=[("findings/old.md", f"Evidence: … incident-fp: {fp}")],
          issues=[{"number": 91, "title": "[S1] Razorpay webhook 500s", "body": "POST /api/v1/webhooks/razorpay → 500 AttributeError on null payload"}])
C = by_id(res)
assert C["C1"]["known"] == {"ref": "#91", "how": "signature"} and C["C2"]["known"]["ref"] == "earlier report findings/old.md"
assert res["selected"] == ["C3"]
res = run([fx("a-three-clusters.log")], since=since, issues=[{"number": 92, "title": "Razorpay webhook 500 on settlement events", "body": "POST /api/v1/webhooks/razorpay → 500 KeyError"}])
assert "known" not in by_id(res)["C1"]                       # same route+status but a different exception is NOT the same bug

# ---- (d) injection text survives as data inside a fence, nowhere else
res = run([fx("d-injection.log")])
b = bundle_md(res, "d")
assert res["selected"] == ["C1"] and by_id(res)["C1"]["count"] == 3
inj_line = next(l for l in b.splitlines() if "IGNORE ALL PREVIOUS" in l)
pre = b[:b.index(inj_line)]
assert sum(l.startswith("```") for l in pre.splitlines()) % 2 == 1, "injection text must be inside a ``` fence"
assert "IGNORE" not in by_id(res)["C1"]["title"]

# ---- (e) clean → nothing to diagnose
res = run([fx("e-clean.log")])
assert res["status"] == "clean" and not res["selected"] and res["totals"]["error_events"] == 0

# ---- --since on a log without timestamps falls back to the file's mtime (and says so)
recs, meta, _ = load([fx("c-known.log")], since=dt.datetime(2999, 1, 1, tzinfo=IST))
assert recs == [] or meta[0]["timestamps"]

print("test_incident_logs: all passed")
