#!/usr/bin/env python3
"""Configuration checks for the Torqe security audit — static, deterministic, no app import.

  settings_fields()   app/config.py Settings fields: default, line, has a validator
  check_config()      insecure defaults (secrets with a literal default, CORS wildcard, debug flags, public API docs, cookies)
  check_dev_bypass()  `if not settings.X` branches that depend only on an empty env var
  scan_secrets()      key-like values in git-tracked files — values are MASKED; the raw value never leaves this process
  check_schemas()     password_hash in a schema (ARCH-006)
  check_aadhaar()     full-Aadhaar patterns in logs / models / literals (ARCH-012)
  known_gaps()        the pilot notes' four known gaps, re-verified against the code (PRESENT / NOT PRESENT + evidence)

Every finding: {rule, severity HIGH|MEDIUM|LOW, file, line, title, detail}.
"""
from __future__ import annotations

import ast, glob, hashlib, math, os, re, subprocess

SECRET_NAME = re.compile(r"SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|ENCRYPTION_KEY|PRIVATE_KEY|_KEY$")
PLACEHOLDER = re.compile(r"your|change|example|placeholder|dummy|sample|xxxx|<|\.\.\.|here$|test|fake|mock|redacted", re.I)

# (kind, regex, severity) — high-confidence provider formats first, generic assignment last
SECRET_PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"), "HIGH"),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "HIGH"),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"), "HIGH"),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b"), "HIGH"),
    ("razorpay-key", re.compile(r"\brzp_(?:live|test)_[A-Za-z0-9]{10,}"), "HIGH"),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"), "HIGH"),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), "HIGH"),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "HIGH"),
    ("sentry-dsn", re.compile(r"https://[0-9a-f]{32}@[\w.-]+/\d+"), "MEDIUM"),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "MEDIUM"),
]
GENERIC = re.compile(r"""(?i)\b([A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|PRIVATE_KEY|ENCRYPTION_KEY)[A-Z0-9_]*)["']?\s*[:=]\s*(["']?)([A-Za-z0-9+/_\-=]{20,})\2""")
SKIP_PATH = re.compile(r"(^|/)(node_modules|dist|build|\.venv|__pycache__)/|package-lock\.json$|\.lock$|\.(png|jpg|jpeg|gif|svg|ico|pdf|woff2?|ttf|zip|gz|map)$")
LOW_TRUST_PATH = re.compile(r"(^|/)(tests?|__tests__|evals|fixtures|docs)/|(^|/)test_[^/]*\.py$|\.test\.|\.spec\.|\.md$|\.example$")


def mask(value: str) -> str:
    """Never print a found secret in full: first 4 chars + length + short hash (enough to identify, not to use)."""
    return f"{value[:4]}…[{len(value)} chars, sha256:{hashlib.sha256(value.encode()).hexdigest()[:8]}]"


def _entropy(s: str) -> float:
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s))


def _finding(rule, severity, file, line, title, detail) -> dict:
    return {"rule": rule, "severity": severity, "file": file, "line": line, "title": title, "detail": detail}


def _read(path):
    try: return open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError): return None


# ── app/config.py ────────────────────────────────────────────────────────────────────────────────────

def settings_fields(root: str) -> dict[str, dict]:
    """Settings field → {default (python literal or None = required), line, validated}."""
    path = os.path.join(root, "app", "config.py")
    if not os.path.exists(path): return {}
    fields, validated = {}, set()
    for cls in [n for n in ast.parse(open(path).read()).body if isinstance(n, ast.ClassDef)]:
        if not any(getattr(b, "id", getattr(b, "attr", "")) == "BaseSettings" for b in cls.bases): continue
        for n in cls.body:
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                has = n.value is not None and isinstance(n.value, ast.Constant)
                fields[n.target.id] = {"default": n.value.value if has else None, "required": n.value is None, "line": n.lineno}
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for d in n.decorator_list:
                    if isinstance(d, ast.Call) and getattr(d.func, "id", getattr(d.func, "attr", "")) in ("field_validator", "validator"):
                        validated |= {a.value for a in d.args if isinstance(a, ast.Constant)}
    for k, f in fields.items(): f["validated"] = k in validated
    return fields


def check_config(root: str) -> list[dict]:
    out, cfg, fields = [], "app/config.py", settings_fields(root)
    for name, f in fields.items():
        d = f["default"]
        if SECRET_NAME.search(name) and isinstance(d, str) and d and not d.startswith("http"):
            out.append(_finding("C-SECRET-DEFAULT", "HIGH", cfg, f["line"], f"{name} has a hardcoded default value",
                                f"default = {mask(d)}; a deployment that forgets to set {name} silently runs with a secret that is in the repo"
                                + ("" if f["validated"] else "; no validator rejects it")))
        if isinstance(d, str) and re.search(r"://[^/\s:@]+:[^/\s:@]+@", d):
            out.append(_finding("C-DB-DEFAULT-CREDS", "LOW", cfg, f["line"], f"{name} default embeds credentials",
                                "the default connection URL contains a username and password; production must override it"))
        if re.search(r"(^|_)DEBUG$|RELOAD$", name) and d is True:
            out.append(_finding("C-DEBUG", "MEDIUM", cfg, f["line"], f"{name} defaults to True", "debug behaviour is on unless the environment turns it off"))
    jwt = fields.get("JWT_SECRET_KEY")
    if jwt and (not jwt["required"] and not jwt["validated"]):
        out.append(_finding("C-JWT-DEFAULT", "HIGH", cfg, jwt["line"], "JWT_SECRET_KEY has a default and no validator", "tokens can be forged with the default secret"))

    main_rel = "app/main.py"; src = _read(os.path.join(root, main_rel))
    if src:
        tree = ast.parse(src)
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call): continue
            fname = getattr(n.func, "id", getattr(n.func, "attr", ""))
            kws = {k.arg: k.value for k in n.keywords if k.arg}
            if fname == "add_middleware" and n.args and getattr(n.args[0], "id", "") == "CORSMiddleware":
                origins, creds = kws.get("allow_origins"), kws.get("allow_credentials")
                with_creds = isinstance(creds, ast.Constant) and creds.value is True
                lit = [e.value for e in getattr(origins, "elts", []) if isinstance(e, ast.Constant)]
                env_default = str((fields.get("CORS_ALLOWED_ORIGINS") or {}).get("default") or "")
                if "*" in lit or "*" in [o.strip() for o in env_default.split(",")]:
                    out.append(_finding("C-CORS-WILDCARD", "HIGH", main_rel, n.lineno, "CORS allows every origin (`*`)",
                                        f"allow_origins is a wildcard{' with allow_credentials=True' if with_creds else ''}; any website can call the API from a logged-in browser"))
                elif not lit and with_creds and '"*"' not in (_read(os.path.join(root, cfg)) or "") and "'*'" not in (_read(os.path.join(root, cfg)) or ""):
                    f = fields.get("CORS_ALLOWED_ORIGINS", {"line": 1})
                    out.append(_finding("C-CORS-ENV-WILDCARD", "LOW", cfg, f["line"], "CORS origin list from env does not reject `*`",
                                        f"allow_origins comes from the environment and allow_credentials=True ({main_rel}:{n.lineno}); nothing rejects CORS_ALLOWED_ORIGINS=* in production"))
            if fname == "FastAPI":
                if isinstance(kws.get("debug"), ast.Constant) and kws["debug"].value is True:
                    out.append(_finding("C-DEBUG", "HIGH", main_rel, n.lineno, "FastAPI(debug=True)", "tracebacks are returned to clients"))
                if "docs_url" not in kws and "openapi_url" not in kws:
                    out.append(_finding("C-DOCS-PUBLIC", "LOW", main_rel, n.lineno, "Interactive API docs and OpenAPI schema are served in every environment",
                                        "FastAPI() is created without docs_url/openapi_url; /docs and /openapi.json list every route, including admin ones, to anonymous callers"))
    for path in sorted(glob.glob(os.path.join(root, "app", "**", "*.py"), recursive=True)):
        rel, src = os.path.relpath(path, root), _read(path)
        if not src or "set_cookie" not in src: continue
        for n in ast.walk(ast.parse(src)):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "set_cookie":
                kws = {k.arg: getattr(k.value, "value", None) for k in n.keywords}
                missing = [k for k in ("httponly", "secure") if kws.get(k) is not True]
                if missing: out.append(_finding("C-COOKIE-FLAGS", "MEDIUM", rel, n.lineno, "Cookie set without " + "/".join(missing), "session cookies must be HttpOnly and Secure"))
    return out


# ── dev-mode bypasses ────────────────────────────────────────────────────────────────────────────────

def _bypass_severity(rel: str) -> str:
    if rel.startswith("app/dependencies/"): return "HIGH"                       # an auth gate that switches itself off
    if re.match(r"app/(routers|services|core|middleware)/", rel): return "MEDIUM"
    return "LOW"                                                                # integrations / rag / jobs: feature degrades, no gate skipped


def check_dev_bypass(root: str) -> list[dict]:
    """`if not settings.X:` (or `return not settings.X`) where X defaults to "" — behaviour that depends only on an env var being empty."""
    fields, out, low = settings_fields(root), [], []
    has_env_flag = any(re.fullmatch(r"(APP_)?ENV(IRONMENT)?|DEBUG|IS_PRODUCTION", k) for k in fields)
    for path in sorted(glob.glob(os.path.join(root, "app", "**", "*.py"), recursive=True)):
        rel, src = os.path.relpath(path, root), _read(path)
        if not src or "settings." not in src or rel == "app/config.py": continue
        tree = ast.parse(src)
        parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        for n in ast.walk(tree):
            if not (isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not) and isinstance(n.operand, ast.Attribute)
                    and getattr(n.operand.value, "id", "") == "settings"): continue
            name = n.operand.attr; f = fields.get(name)
            if f is None or f["default"] not in ("", None) or f["required"] or f["validated"]: continue
            p = n
            while p in parents and not isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)): p = parents[p]
            fn = p.name if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<module>"
            sev = _bypass_severity(rel)
            detail = (f"`not settings.{name}` in {fn}(): {name} defaults to \"\" ({'app/config.py'}:{f['line']}), so a production deployment "
                      f"without it takes the dev branch" + ("" if has_env_flag else "; Settings has no environment/production flag to forbid this"))
            item = _finding("C-DEV-BYPASS", sev, rel, n.lineno, f"Dev-mode branch depends only on empty {name}", detail)
            (low if sev == "LOW" else out).append(item)
    if low:                                                                     # one grouped candidate — these degrade a feature, they skip no gate
        first = low[0]
        out.append(_finding("C-DEV-BYPASS", "LOW", first["file"], first["line"], f"{len(low)} dev-mode fallbacks in integrations/AI code depend only on an empty env var",
                            "mock/fallback path is taken when the key is unset: " + ", ".join(f"{x['file']}:{x['line']}" for x in low)))
    return out


# ── committed secrets ────────────────────────────────────────────────────────────────────────────────

def _tracked(root: str) -> list[str]:
    r = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True)
    return r.stdout.split("\n") if r.returncode == 0 else []


def find_secrets(text: str, rel: str = "") -> list[dict]:
    """Key-like values in one text. Returns dicts WITH the raw value under `raw` — callers must strip it before writing anything."""
    out, seen = [], set()
    for i, line in enumerate(text.split("\n"), 1):
        if len(line) > 2000: continue                                           # minified bundles
        for kind, rx, sev in SECRET_PATTERNS:
            for m in rx.finditer(line):
                if (i, m.group(0)) not in seen and not re.search(r"example|xxxx|placeholder", m.group(0), re.I):   # rzp_test_… is still a key
                    seen.add((i, m.group(0))); out.append({"kind": kind, "severity": sev, "line": i, "raw": m.group(0)})
        for m in GENERIC.finditer(line):
            name, quoted, val = m.group(1), m.group(2), m.group(3)
            if (i, val) in seen or PLACEHOLDER.search(val) or PLACEHOLDER.search(name): continue
            if rel.endswith((".py", ".ts", ".tsx", ".js", ".jsx")) and not quoted: continue      # in code only a string literal is a value
            if not (re.search(r"\d", val) and re.search(r"[A-Za-z]", val)) or _entropy(val) < 3.5: continue
            seen.add((i, val)); out.append({"kind": f"assignment:{name}", "severity": "MEDIUM", "line": i, "raw": val})
    return out


def scan_secrets(root: str, files: list[str] | None = None) -> list[dict]:
    """Findings for key-like values in git-tracked files under root. `raw` is kept on each finding for the masking check only."""
    out = []
    for rel in (files if files is not None else _tracked(root)):
        if not rel or SKIP_PATH.search(rel): continue
        path = os.path.join(root, rel)
        if not os.path.isfile(path) or os.path.getsize(path) > 1_000_000: continue
        text = _read(path)
        if text is None: continue
        for s in find_secrets(text, rel):
            # test/doc files: provider-format keys are usually fixtures — still a candidate (MEDIUM) for the agent to judge, never silently dropped
            sev = ("MEDIUM" if s["severity"] == "HIGH" else "LOW") if LOW_TRUST_PATH.search(rel) else s["severity"]
            f = _finding("C-COMMITTED-SECRET", sev, rel, s["line"], f"Key-like value committed ({s['kind']})",
                         f"value {mask(s['raw'])} is in a git-tracked file; if real it must be rotated and removed from history")
            f["raw"] = s["raw"]; out.append(f)
    return out


def unmasked_secrets(report_text: str, raw_values: list[str]) -> list[str]:
    """Masked descriptions of any secret that appears in full in a report (known raw values + anything key-like the report itself contains)."""
    hits = {mask(v) for v in raw_values if v and v in report_text}
    hits |= {mask(s["raw"]) for s in find_secrets(report_text, "report.md") if s["severity"] == "HIGH" or s["kind"] in ("jwt", "sentry-dsn")}
    return sorted(hits)


# ── schemas (ARCH-006) and Aadhaar (ARCH-012) ───────────────────────────────────────────────────────

def check_schemas(root: str) -> list[dict]:
    out = []
    for path in sorted(glob.glob(os.path.join(root, "app", "schemas", "*.py"))):
        rel = os.path.relpath(path, root)
        for cls in [n for n in ast.walk(ast.parse(open(path).read())) if isinstance(n, ast.ClassDef)]:
            for n in cls.body:
                if not (isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)): continue
                f = n.target.id
                if f in ("password_hash", "hashed_password") or (f == "password" and re.search(r"Response|Public|Out$|Profile|Result|Detail|Summary", cls.name)):
                    out.append(_finding("C-PASSWORD-HASH", "HIGH", rel, n.lineno, f"`{f}` is a field of schema {cls.name} (ARCH-006)",
                                        "a password or its hash must never be part of a response schema"))
    return out


AADHAAR_SAFE = re.compile(r"mask|last|status|hash|ref|request|session|verified|callback|consent|initiat|otp|data$|kyc", re.I)


def check_aadhaar(root: str) -> list[dict]:
    out = []
    for path in sorted(glob.glob(os.path.join(root, "app", "**", "*.py"), recursive=True)):
        rel, src = os.path.relpath(path, root), _read(path)
        if not src: continue
        tree = ast.parse(src)
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and ((isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") in ("logger", "logging", "log", "_logger"))
                                            or getattr(n.func, "id", "") == "print"):
                names = {x.id if isinstance(x, ast.Name) else x.attr for a in n.args[1:] + [k.value for k in n.keywords] + n.args[:1]
                         for x in ast.walk(a) if isinstance(x, (ast.Name, ast.Attribute))}
                bad = sorted(v for v in names if re.search(r"aadhaar|id_number", v, re.I) and not AADHAAR_SAFE.search(v))
                if bad: out.append(_finding("C-AADHAAR-LOG", "MEDIUM", rel, n.lineno, "Aadhaar value passed to a log call (ARCH-012)", f"logged name(s): {', '.join(bad)}"))
            if rel.startswith("app/models/") and isinstance(n, (ast.Assign, ast.AnnAssign)):
                t = n.targets[0] if isinstance(n, ast.Assign) else n.target
                if isinstance(t, ast.Name) and re.fullmatch(r"aadhaar(_number|_no|_num|_full)?", t.id):
                    out.append(_finding("C-AADHAAR-STORED", "HIGH", rel, n.lineno, f"Model column `{t.id}` can hold a full Aadhaar number (ARCH-012)", "only a masked value / last 4 digits may be stored"))
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"\d{4}[ -]?\d{4}[ -]?\d{4}", n.value.strip()):
                out.append(_finding("C-AADHAAR-LITERAL", "MEDIUM", rel, n.lineno, "12-digit Aadhaar-shaped literal in application code (ARCH-012)", f"literal {mask(n.value.strip())}"))
    return out


# ── the pilot notes' known gaps, re-verified ────────────────────────────────────────────────────────

def known_gaps(root: str, findings: list[dict]) -> list[dict]:
    """Status of the four known gaps from the pilot notes, from the code as it is now (do not assume)."""
    fields, has = settings_fields(root), lambda rule: next((f for f in findings if f["rule"] == rule), None)
    def row(gap, f, ok_evidence): return {"gap": gap, "status": "PRESENT" if f else "NOT PRESENT", "evidence": f"{f['file']}:{f['line']} — {f['title']}" if f else ok_evidence}
    jwt = fields.get("JWT_SECRET_KEY", {})
    email = next((f for f in findings if f["rule"] == "C-DEV-BYPASS" and "require_email_verified" in f["detail"]), None)
    sentry_init = any("sentry_sdk.init" in (_read(p) or "") for p in glob.glob(os.path.join(root, "app", "**", "*.py"), recursive=True))
    sentry_called = "init_sentry()" in (_read(os.path.join(root, "app", "main.py")) or "") or "sentry_sdk.init" in (_read(os.path.join(root, "app", "main.py")) or "")
    sentry = None if (sentry_init and sentry_called) else {"file": "app/main.py", "line": 1, "title": "sentry_sdk.init is never called at startup"}
    return [
        row("CORS wildcard `*`", has("C-CORS-WILDCARD"), f"app/config.py:{fields.get('CORS_ALLOWED_ORIGINS', {}).get('line', '?')} — origins come from CORS_ALLOWED_ORIGINS (default is not a wildcard)"),
        row("JWT secret default `change-me-in-production`", has("C-JWT-DEFAULT") or next((f for f in findings if f["rule"] == "C-SECRET-DEFAULT" and "JWT" in f["title"]), None),
            f"app/config.py:{jwt.get('line', '?')} — JWT_SECRET_KEY is required{' and validated' if jwt.get('validated') else ''}"),
        row("require_email_verified skipped when SUREPASS_API_KEY is empty", email, "no `not settings.SUREPASS_API_KEY` branch in require_email_verified"),
        row("Sentry not wired", sentry, "app/main.py — init_sentry() is called at startup (a no-op while SENTRY_DSN is empty)"),
    ]


def run_all(root: str) -> tuple[list[dict], list[str]]:
    """(findings without raw values, raw secret values for the masking check)."""
    secrets = scan_secrets(root)
    raw = [s.pop("raw") for s in secrets]
    sentry = []
    findings = check_config(root) + check_dev_bypass(root) + secrets + check_schemas(root) + check_aadhaar(root)
    gaps = known_gaps(root, findings)
    if gaps[3]["status"] == "PRESENT":
        sentry = [_finding("C-SENTRY", "MEDIUM", "app/main.py", 1, "Sentry is not initialised at startup", "production errors would go unreported")]
    return findings + sentry, raw
