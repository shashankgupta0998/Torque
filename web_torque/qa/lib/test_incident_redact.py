"""Redaction tests for the incident-triager — run: python3 qa/lib/test_incident_redact.py  (no model, $0)
Every value below is made up. The rule under test: no raw value survives, in any carrier (URL, JSON, traceback)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from incident_redact import Redactor, strict_leaks, unknown_markers, verhoeff_ok, PII_FINDING_KINDS

PHONE, PHONE2, EMAIL = "9876543210", "8123456789", "ravi.kumar@example.com"
AADHAAR = "499118665246"                         # the UIDAI sample number — passes the Verhoeff checksum
JWT = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI0Iiwicm9sZSI6ImN1c3RvbWVyIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1r_wW1gFWFOEjXk"

def red(text):
    r = Redactor(); return r.redact(text, "t:1"), r

def kinds(r): return sorted(r.counts())

# ---- phones: bare, prefixed, spaced, URL-encoded, in a path, in JSON, in a traceback
for carrier in (f"sent to {PHONE}", f"to +91{PHONE}", f"to +91 {PHONE}", f"to 91-{PHONE}", f"to 0{PHONE}", f"to 98765 43210",
                f'GET /api/v1/admin/users?search={PHONE}&page=1 HTTP/1.1', f"GET /api/v1/users/{PHONE}/kyc", f"phone=%2B91{PHONE}",
                f'{{"phone": "{PHONE}", "name": "x"}}', f"ValueError: invalid literal for int() with base 10: '{PHONE}'",
                f"DETAIL:  Key (phone)=({PHONE}) already exists.", f"[parameters: ('Ravi', '{PHONE}', 4)]"):
    out, r = red(carrier)
    assert PHONE not in out and "43210" not in out, (carrier, out)
    assert "[PHONE-1]" in out and kinds(r) == ["PHONE"], (carrier, out, kinds(r))
out, r = red(f"919876543210 then {PHONE} then {PHONE2}")          # 91-prefixed 12 digits = the same phone, not an Aadhaar
assert out == "[PHONE-1] then [PHONE-1] then [PHONE-2]", out          # same value → same pseudonym; distinct users stay countable

# ---- Aadhaar: 12 digits, grouped forms; the masked form is kept
for carrier in (f"aadhaar {AADHAAR} verified", "aadhaar 4991 1866 5246", "aadhaar 4991-1866-5246", f'{{"aadhaar_number":"{AADHAAR}"}}',
                f"/kyc/aadhaar/{AADHAAR}/status", f"KeyError: '{AADHAAR}'"):
    out, r = red(carrier)
    assert "[AADHAAR]" in out and "5246" not in out and "4991" not in out, (carrier, out)
    assert kinds(r) == ["AADHAAR"] and "passes" in r.hits[0]["note"], (carrier, kinds(r), r.hits)
out, r = red("order ref 123456789012 created")                      # any 12-digit number is treated as Aadhaar-like (safe side)
assert "[AADHAAR]" in out and "fails" in r.hits[0]["note"]
out, r = red("stored aadhaar_number_masked=XXXX-XXXX-5246 for customer 12")
assert "XXXX-XXXX-5246" in out and not r.hits, out                  # masked form is what ARCH-012 asks for — keep it
assert verhoeff_ok(AADHAAR) and not verhoeff_ok("123456789012")

# ---- emails, also URL-encoded and as the app's phone-shaped login emails
out, r = red(f"login failed for {EMAIL}; GET /x?email=ravi%40example.com; user 9999999999@admin.torqe.in")
assert "@" not in out and "example.com" not in out and "9999999999" not in out, out
assert kinds(r) == ["EMAIL"] and out.count("[EMAIL-") == 3, (out, kinds(r))

# ---- tokens and secrets
out, r = red(f'headers={{"Authorization": "Bearer {JWT}"}}')
assert "eyJ" not in out and "[JWT]" in out, out
out, r = red("Authorization: Bearer 3f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c")
assert "3f9a8b7c" not in out and "[TOKEN]" in out and "TOKEN" in kinds(r), out
out, r = red(f"GET /api/v1/auth/verify-email?token={JWT}&next=/home HTTP/1.1")
assert "eyJ" not in out and "next=/home" in out, out
out, r = red("GET /api/v1/auth/reset?token=c0ffee12-aaaa-4bbb-8ccc-1234567890ab HTTP/1.1")   # a uuid used as a token is still a secret
assert "c0ffee12" not in out and "[SECRET]" in out, out
for carrier in ('{"email": "a@b.co", "password": "Hunter2!pass"}', "body={'password': 'Hunter2!pass', 'otp': '482913'}",
                "password=Hunter2!pass&remember=1", 'login(password="Hunter2!pass")', "RAZORPAY_KEY_SECRET=Hunter2!pass",
                "POST /x?api_key=Hunter2!pass", '"refresh_token":"Hunter2!pass"', "hub.verify_token=Hunter2!pass"):
    out, r = red(carrier)
    assert "Hunter2" not in out and "482913" not in out and "[SECRET]" in out, (carrier, out)
    assert "SECRET" in kinds(r), (carrier, kinds(r))
out, r = red('{"password": "two words here 1"}')
assert "two words" not in out, out                                   # quoted values with spaces
for key in ("rzp_live_AbCdEf123456Gh", "sk-ant-api03-abcdefghijklmnop1234", "AKIAIOSFODNN7EXAMPLE", "gAAAAABlY2hlY2tfdGhpc19pc19mZXJuZXRfY2lwaGVy"):
    out, r = red(f"client init with {key} ok")
    assert key not in out and "[API_KEY]" in out, (key, out)
out, r = red("cannot connect to postgresql+asyncpg://torqe:s3cretPw@db.internal:5432/torqe")
assert "s3cretPw" not in out and "torqe:" not in out and "[CRED]" in out and "db.internal" in out, out
out, r = red("Razorpay refund failed for pay_Nf3kLm9PqRs2Tu on order_Nf3kLm9PqRs2Tv and again pay_Nf3kLm9PqRs2Tu")
assert out.count("[RZP_PAY-1]") == 2 and "[RZP_ORDER-1]" in out and "Nf3kLm" not in out and not r.hits, out
out, r = red("PAN ABCDE1234F, licence MH12 20110012345")
assert "[PAN]" in out and "[DL]" in out and "1234F" not in out and "0012345" not in out, out

# ---- prose that only looks like a credential is redacted quietly, never counted as a finding
out, r = red("WARNING: token: expired; Basic authentication failed; signature = mismatch")
assert not [h for h in r.hits if h["kind"] in PII_FINDING_KINDS], r.hits
assert "Basic authentication failed" in out, out

# ---- kept: trace ids, timestamps, ports, row ids, durations, local addresses; client IPs become pseudonyms
keep = ('2026-10-02T18:42:01+0530 torqe-vm uvicorn[1234]: INFO:     127.0.0.1:53556 - "GET /api/v1/bookings/7 HTTP/1.1" 404 Not Found '
        'trace_id=921b4a0b-86aa-417c-bdee-45da20391b90 took 0.123456789012s at 1759400000.5 pid 20261002184201')
out, r = red(keep)
assert out == keep and not r.hits, out
out, r = red('INFO:     203.0.113.9:4411 - "GET /health HTTP/1.1" 200 OK ... 203.0.113.9 ... 198.51.100.7')
assert out.count("[IP-1]") == 2 and "[IP-2]" in out and "203.0" not in out and not r.hits, out
out, r = red("uuid tail 921b4a0b-86aa-417c-bdee-123456789012 is not an Aadhaar")
assert "123456789012" in out and not r.hits, out

# ---- a real traceback shape: values inside frames, messages and SQL parameters
TB = f'''Traceback (most recent call last):
  File "/srv/torqe/web_torque/app/services/auth_service.py", line 188, in login_user
    result = await db.execute(select(User).where(func.lower(User.email) == '{EMAIL}'))
sqlalchemy.exc.IntegrityError: (asyncpg.exceptions.UniqueViolationError) duplicate key
DETAIL:  Key (email)=({EMAIL}) already exists.
[SQL: INSERT INTO users (email, phone, aadhaar) VALUES ($1, $2, $3)]
[parameters: ('{EMAIL}', '+91{PHONE}', '{AADHAAR}')]'''
r = Redactor(); out = "\n".join(r.redact(l, f"log1:{n}") for n, l in enumerate(TB.split("\n"), 1))
for raw in (EMAIL, PHONE, AADHAAR, "example.com"):
    assert raw not in out, raw
assert 'app/services/auth_service.py", line 188, in login_user' in out and "IntegrityError" in out     # structure survives
assert kinds(r) == ["AADHAAR", "EMAIL", "PHONE"] and {h["where"] for h in r.hits} == {"log1:3", "log1:5", "log1:7"}
assert all(set(h) == {"kind", "where", "note"} for h in r.hits)        # a hit records WHERE, never the value
assert {EMAIL, AADHAAR} <= r.originals                                 # memory only — used for the leak check

# ---- output checks used on the agent's report
assert strict_leaks(f"customer {PHONE} was affected") == ["PHONE"]
assert strict_leaks(f"mail {EMAIL}, id {AADHAAR}") == ["AADHAAR", "EMAIL"]
assert strict_leaks("`app/routers/webhooks.py:72` — signature = request.headers.get('X-Sig'); 6× since 18:42; [PHONE-1] affected") == []
assert unknown_markers("users [PHONE-1] and [PHONE-9], token [JWT]", {"[PHONE-1]", "[JWT]"}) == ["[PHONE-9]"]
red2 = Redactor(); once = red2.redact(f"to {PHONE} via {EMAIL}")
assert red2.redact(once) == once                                       # idempotent: redacting redacted text changes nothing

print("test_incident_redact: all passed")
