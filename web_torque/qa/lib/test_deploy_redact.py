"""Redaction tests — run: python3 qa/lib/test_deploy_redact.py  ($0). The model must never see these values."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deploy_redact import redact, write_bundle

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI0Iiwicm9sZSI6ImN1c3RvbWVyIn0.c2lnbmF0dXJlLWhlcmU"

def gone(raw, *secrets):
    out = redact(raw)
    for s in secrets:
        assert s not in out, f"{s!r} survived: {out!r}"
    return out

def test_tokens_and_bearer():
    gone(f"Authorization: Bearer {JWT}", JWT, "eyJhbGci")
    gone(f'{{"access_token": "{JWT}"}}', JWT)
    gone("token=abc123def456ghi789", "abc123def456ghi789")

def test_passwords_and_secret_settings():
    out = gone('{"email": "customer@test.com", "password": "customer123!"}', "customer123!", "customer@test.com")
    assert '"password": [REDACTED]' in out, "the NAME stays — it is useful evidence"
    gone("JWT_SECRET_KEY=s3cr3t-value-that-is-long-enough-123", "s3cr3t-value")
    gone("ENCRYPTION_KEY=l_jryf6mFaFW8ehRU5pzlR7O1m1w6opK6w9IT7ZQVbM=", "l_jryf6mFaFW8ehRU5pzlR7O1m1w6opK6w9IT7ZQVbM")
    gone("  Value error, too short [type=value_error, input_value='hunter2hunter2', input_type=str]", "hunter2hunter2")

def test_db_url_keeps_host():
    out = gone("connect postgresql+asyncpg://torqe:pa55w0rd@db.internal:5432/torqe failed", "pa55w0rd", "torqe:pa55")
    assert "db.internal:5432/torqe" in out

def test_pii():
    gone("user 9876543210 logged in; alt +91 98765 43210".replace("98765 43210", "9876543210"), "9876543210")
    gone("phone +91-9123456789", "9123456789")
    gone("aadhaar 1234 5678 9012 and 123456789012", "1234 5678 9012", "123456789012")
    gone("mail sent to ravi.k@example.co.in", "ravi.k@example.co.in")

def test_keeps_useful_evidence():
    s = "INFO: 127.0.0.1:50812 - \"GET /health HTTP/1.1\" 200 OK  sha faaecd6698944a588b8e68a13446bf0d111626ea  port 8013  release 20261002T191324-faaecd6"
    assert redact(s) == s, redact(s)
    s = 'sqlalchemy.exc.ProgrammingError: column "odometer_km" does not exist  revision 018'
    assert redact(s) == s

def test_ansi_stripped():
    assert redact("\x1b[35mValueError\x1b[0m: boom") == "ValueError: boom"

def test_bundle_tails_and_redacts():
    d = tempfile.mkdtemp()
    log = "\n".join(f"line {i}" for i in range(200)) + f"\nBearer {JWT}"
    write_bundle(d, {"outcome": "ROLLED BACK", "note": "password=abc12345"}, {"logs/api.log": log, "health.txt": ""}, log_lines=50)
    api = open(os.path.join(d, "logs", "api.log")).read()
    assert len(api.splitlines()) == 50 and JWT not in api and "line 199" in api
    assert "abc12345" not in open(os.path.join(d, "summary.json")).read()
    assert "empty" in open(os.path.join(d, "health.txt")).read()
    json.load(open(os.path.join(d, "summary.json")))   # still valid JSON after redaction


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for n, f in tests:
        f(); print(f"ok  {n}")
    print(f"\n{len(tests)} passed")
