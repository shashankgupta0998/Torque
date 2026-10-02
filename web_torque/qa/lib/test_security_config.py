#!/usr/bin/env python3
"""Tests for security_config.py on synthetic files. Run: python3 qa/lib/test_security_config.py
The fake keys below are assembled at runtime so this file itself never contains a key-shaped literal."""
import os, sys, tempfile, textwrap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import security_config as sc  # noqa: E402

FAKE_RZP = "rzp_" + "live_" + "Ab12Cd34Ef56Gh"
FAKE_AWS = "AKIA" + "IOSFODNN7EXAMPL" + "Q"
FAKE_GENERIC = "q7Zp2Lk9" + "Xv4Tn8Rb3Wm6Yc1D"


def app(files: dict) -> str:
    root = tempfile.mkdtemp(prefix="sec-config-")
    for rel, src in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        open(os.path.join(root, rel), "w").write(textwrap.dedent(src))
    return root


BAD = app({
    "app/config.py": '''
        class Settings(BaseSettings):
            DATABASE_URL: str = "postgresql+asyncpg://u:p@localhost:5432/db"
            JWT_SECRET_KEY: str = "change-me-in-production"
            ENCRYPTION_KEY: str
            SUREPASS_API_KEY: str = ""
            OPENAI_API_KEY: str = ""
            CORS_ALLOWED_ORIGINS: str = "*"
            DEBUG: bool = True
        settings = Settings()
    ''',
    "app/main.py": '''
        app = FastAPI(title="x", debug=True)
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=True)
    ''',
    "app/dependencies/auth.py": '''
        async def require_email_verified(user):
            if user.role == "customer" and not user.is_email_verified:
                if not settings.SUREPASS_API_KEY:
                    return user
                raise X
    ''',
    "app/routers/kyc.py": '''
        async def initiate(user):
            if not settings.SUREPASS_API_KEY:
                return {"mock": True}
    ''',
    "app/rag/search.py": '''
        def embed(q):
            if not settings.OPENAI_API_KEY:
                return []
        def other(q):
            if not settings.OPENAI_API_KEY:
                return None
    ''',
    "app/routers/auth.py": '''
        def f(response, t):
            response.set_cookie(key="refresh_token", value=t, httponly=True)
    ''',
    "app/schemas/auth.py": '''
        class UserPublic(BaseModel):
            id: int
            password_hash: str
        class LoginDTO(BaseModel):
            password: str
        class ProfileResponse(BaseModel):
            password: str
    ''',
    "app/models/kyc.py": '''
        class CustomerKYC(Base):
            aadhaar_number = mapped_column(String(12))
            aadhaar_number_masked = mapped_column(String(14))
    ''',
    "app/services/kyc_service.py": '''
        def process(aadhaar_number, aadhaar_data, masked):
            logger.info("verifying %s", aadhaar_number)
            logger.info("callback for request %s status %s", aadhaar_data, masked)
            sample = "1234 5678 9012"
    ''',
})
GOOD = app({
    "app/config.py": '''
        class Settings(BaseSettings):
            JWT_SECRET_KEY: str
            SENTRY_DSN: str = ""
            SUREPASS_API_KEY: str = ""
            CORS_ALLOWED_ORIGINS: str = "http://localhost:5173"
            @field_validator("JWT_SECRET_KEY")
            @classmethod
            def _v(cls, v): return v
            @property
            def cors_origins_list(self):
                return [o for o in self.CORS_ALLOWED_ORIGINS.split(",") if o != "*"]
        settings = Settings()
    ''',
    "app/main.py": '''
        init_sentry()
        app = FastAPI(title="x", docs_url=None, openapi_url=None)
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=True)
    ''',
    "app/core/observability.py": "def init_sentry():\n    sentry_sdk.init(dsn=settings.SENTRY_DSN)\n",
    "app/routers/auth.py": "def f(response, t):\n    response.set_cookie(key='r', value=t, httponly=True, secure=True)\n",
    "app/schemas/auth.py": "class UserPublic(BaseModel):\n    id: int\nclass LoginDTO(BaseModel):\n    password: str\n",
})

def rules(fs): return sorted({f["rule"] for f in fs})
def by(fs, rule): return [f for f in fs if f["rule"] == rule]

# ---- settings parsing
f = sc.settings_fields(BAD)
assert f["ENCRYPTION_KEY"]["required"] and f["JWT_SECRET_KEY"]["default"] == "change-me-in-production" and not f["JWT_SECRET_KEY"]["validated"]
assert sc.settings_fields(GOOD)["JWT_SECRET_KEY"]["validated"]

# ---- insecure defaults
bad = sc.check_config(BAD)
assert {"C-SECRET-DEFAULT", "C-JWT-DEFAULT", "C-CORS-WILDCARD", "C-DEBUG", "C-DB-DEFAULT-CREDS", "C-DOCS-PUBLIC", "C-COOKIE-FLAGS"} <= set(rules(bad)), rules(bad)
jwt = by(bad, "C-SECRET-DEFAULT")[0]
assert jwt["severity"] == "HIGH" and "change-me-in-production" not in jwt["detail"] and "chan…" in jwt["detail"]      # the default secret is masked
assert by(bad, "C-CORS-WILDCARD")[0]["severity"] == "HIGH" and "allow_credentials=True" in by(bad, "C-CORS-WILDCARD")[0]["detail"]
assert {x["severity"] for x in by(bad, "C-DEBUG")} == {"HIGH", "MEDIUM"}                                               # FastAPI(debug=True) + DEBUG default True
assert "secure" in by(bad, "C-COOKIE-FLAGS")[0]["title"]
assert sc.check_config(GOOD) == [], sc.check_config(GOOD)                                                              # NEGATIVE: a clean config raises nothing

# ---- dev-mode bypasses: severity by where the branch lives; integrations/AI grouped into one LOW
dev = sc.check_dev_bypass(BAD)
sev = {(x["file"], x["severity"]) for x in dev}
assert ("app/dependencies/auth.py", "HIGH") in sev and ("app/routers/kyc.py", "MEDIUM") in sev
low = [x for x in dev if x["severity"] == "LOW"]
assert len(low) == 1 and "2 dev-mode fallbacks" in low[0]["title"]
assert "require_email_verified" in next(x for x in dev if x["severity"] == "HIGH")["detail"]
assert sc.check_dev_bypass(GOOD) == []                                                                                 # NEGATIVE: an empty-default key that gates nothing

# ---- ARCH-006 / ARCH-012
s = sc.check_schemas(BAD)
assert len(s) == 2 and {x["line"] for x in s} == {4, 8}                                                                # password_hash + password in a *Response; LoginDTO.password is fine
assert sc.check_schemas(GOOD) == []
a = sc.check_aadhaar(BAD)
assert rules(a) == ["C-AADHAAR-LITERAL", "C-AADHAAR-LOG", "C-AADHAAR-STORED"], rules(a)
assert len(by(a, "C-AADHAAR-STORED")) == 1 and len(by(a, "C-AADHAAR-LOG")) == 1                                        # masked column / masked log are fine
assert "1234 5678 9012" not in by(a, "C-AADHAAR-LITERAL")[0]["detail"]                                                 # even the literal is masked

# ---- secrets: found, masked, placeholders ignored
text = f'''
RAZORPAY_KEY_ID={FAKE_RZP}
aws = "{FAKE_AWS}"
JWT_SECRET_KEY=
ENCRYPTION_KEY=your-fernet-key-here-your-fernet-key
API_TOKEN = "{FAKE_GENERIC}"
password = settings.SOME_LONG_SETTING_NAME_VALUE
refresh_token = create_refresh_token_value_for_user
'''
found = sc.find_secrets(text, "deploy/prod.env")
kinds = sorted(x["kind"] for x in found)
assert kinds == ["assignment:API_TOKEN", "aws-access-key", "razorpay-key"], kinds
assert sc.find_secrets('token = some_function_name_that_is_long(arg)\n', "app/x.py") == []                             # code identifiers are not secrets
assert sc.find_secrets("JWT_SECRET_KEY=change-me-in-production-please-123\n", ".env.example") == []                    # placeholder
assert [x["kind"] for x in sc.find_secrets("k = rzp_" + "test_" + "Ab12Cd34Ef56Gh", "x.env")] == ["razorpay-key"]             # a test-mode key is still a key
m = sc.mask(FAKE_RZP)
assert FAKE_RZP not in m and m.startswith("rzp_…[") and "sha256:" in m
root = app({"deploy/prod.env": text, "tests/test_x.py": f'API_TOKEN = "{FAKE_GENERIC}"\n', "node_modules/x/k.js": f'k="{FAKE_AWS}"'})
scan = sc.scan_secrets(root, files=["deploy/prod.env", "tests/test_x.py", "node_modules/x/k.js", "missing.txt"])
assert len(scan) == 4 and all(x["raw"] not in x["detail"] and x["raw"] not in x["title"] for x in scan)                # never printed in full
assert [x["severity"] for x in scan if x["file"].startswith("tests/")] == ["LOW"]                                      # fixtures are LOW
root2 = app({"qa/lib/test_redact.py": f'k = "{FAKE_RZP}"\n'})
assert [x["severity"] for x in sc.scan_secrets(root2, files=["qa/lib/test_redact.py"])] == ["MEDIUM"]                   # provider-format key in a test_*.py: demoted, not dropped
assert not any(x["file"].startswith("node_modules") for x in scan)
raw = [x["raw"] for x in scan]

# ---- the masking check the runner applies to the agent's report
assert sc.unmasked_secrets(f"the key {sc.mask(FAKE_RZP)} was found in deploy/prod.env:2", raw) == []                   # NEGATIVE: masked mention is fine
leak = sc.unmasked_secrets(f"the key is {FAKE_RZP}", raw)
assert len(leak) == 1 and FAKE_RZP not in leak[0]
assert sc.unmasked_secrets(f"I also saw {'ghp_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7'} in a log", []) != []            # a key the scan did not know about is still caught

# ---- known gaps are re-verified against the code, not assumed
g = {x["gap"].split(" ")[0]: x["status"] for x in sc.known_gaps(BAD, sc.run_all(BAD)[0])}
assert g == {"CORS": "PRESENT", "JWT": "PRESENT", "require_email_verified": "PRESENT", "Sentry": "PRESENT"}, g
g = {x["gap"].split(" ")[0]: x["status"] for x in sc.known_gaps(GOOD, sc.run_all(GOOD)[0])}
assert g == {"CORS": "NOT PRESENT", "JWT": "NOT PRESENT", "require_email_verified": "NOT PRESENT", "Sentry": "NOT PRESENT"}, g
assert any(x["rule"] == "C-SENTRY" for x in sc.run_all(BAD)[0]) and not any(x["rule"] == "C-SENTRY" for x in sc.run_all(GOOD)[0])
assert all("raw" not in x for x in sc.run_all(BAD)[0])                                                                 # raw values never reach the findings list

print("test_security_config: all assertions passed")
