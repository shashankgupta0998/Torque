#!/usr/bin/env python3
"""Post-deploy smoke suite — deterministic, $0, no model. Answers one question: "can a real user use this release?"

Runs from the deploy machine against the PUBLIC origin (the frontend URL), so it exercises the same path a browser
does: web server → static files, web server → /api proxy → API → Postgres/Redis.
Every check is tagged critical or not. A failed CRITICAL check rolls the release back (qa/lib/deploy_plan.py decides);
a failed non-critical check keeps the release and prints a warning.
Usage: deploy_smoke.py <targets.json> <target> [--out smoke.json]      Tests: test_deploy_smoke.py (fake HTTP)
"""
import json, os, re, subprocess, sys, time, urllib.error, urllib.request


def http_fetch(method, url, headers=None, body=None, timeout=15):
    """→ (status, text). status 0 = no HTTP answer at all (connection refused, timeout)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={**({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def _check(name, critical, ok, detail):
    return {"name": name, "critical": bool(critical), "ok": bool(ok), "detail": str(detail)[:300]}


def _password(acct, env):
    return acct.get("password") or env.get(acct.get("password_env", ""), "")


def run_smoke(cfg, fetch=http_fetch, sleep=time.sleep, env=None, browser=None):
    """cfg = target['smoke']: {base_url, api_probe, accounts: [{role, email|email_env, password|password_env, read, critical}]}.
    Returns the list of checks. `browser` is an optional callable → check dict (the Playwright spec)."""
    env = os.environ if env is None else env
    base, out = cfg["base_url"].rstrip("/"), []

    # 1. the frontend is served, and the JS bundle it points at exists (a missing bundle = white screen for everyone)
    st, html = fetch("GET", base + "/")
    index_ok = st == 200 and 'id="root"' in html
    out.append(_check("frontend-index", True, index_ok, f"GET / → {st}" + ("" if index_ok else " (no React root element in the page)")))
    m = re.search(r'<script[^>]+src="([^"]+\.js)"', html or "")
    if index_ok and m:
        st, _ = fetch("GET", base + m.group(1) if m.group(1).startswith("/") else f"{base}/{m.group(1)}")
        out.append(_check("frontend-bundle", True, st == 200, f"GET {m.group(1)} → {st}"))
    else:
        out.append(_check("frontend-bundle", True, False, "no <script src=…js> in index.html" if index_ok else "not checked — index failed"))

    # 2. deep links work (the web server must hand unknown paths to index.html)
    st, html = fetch("GET", base + "/login")
    out.append(_check("spa-deep-link", False, st == 200 and 'id="root"' in html, f"GET /login → {st}"))

    # 3. the web server forwards /api to the API, and the API answers without a server error
    probe = cfg.get("api_probe", "/api/v1/customers/me")
    st, body = fetch("GET", base + probe)
    out.append(_check("api-through-proxy", True, st in (200, 401, 403) and body.lstrip().startswith("{"),
                      f"GET {probe} (no token) → {st}" + ("" if st else f" {body[:120]}")))

    # 4. per portal: log in, then one authenticated read. Login hits Postgres (user) and Redis (rate limit, session).
    for a in cfg.get("accounts", []):
        role, crit = a["role"], a.get("critical", False)
        email, pw = a.get("email") or env.get(a.get("email_env", ""), ""), _password(a, env)
        if not email or not pw:
            out.append(_check(f"login-{role}", crit, False, "no credentials configured (set the *_env variables named in targets.json)")); continue
        st, body = fetch("POST", base + "/api/v1/auth/login", body={"email": email, "password": pw})
        if st == 429:                                    # Torqe allows 5 logins/min per IP — wait out the window once
            sleep(61); st, body = fetch("POST", base + "/api/v1/auth/login", body={"email": email, "password": pw})
        token = None
        if st == 200:
            try:
                token = json.loads(body).get("access_token")
            except ValueError:
                pass
        out.append(_check(f"login-{role}", crit, bool(token), f"POST /api/v1/auth/login → {st}" + ("" if token else " (no access_token)")))
        if not a.get("read"):
            continue
        if not token:
            out.append(_check(f"read-{role}", crit, False, "not checked — login failed")); continue
        st, body = fetch("GET", base + a["read"], headers={"Authorization": f"Bearer {token}"})
        out.append(_check(f"read-{role}", crit, st == 200, f"GET {a['read']} → {st}"))

    # 5. one real browser flow (never critical: browser tooling can be flaky, and must not roll back production)
    if browser:
        out.append(browser())
    return out


def browser_check(qa_dir, cfg, out_dir, run=subprocess.run):
    """One existing Playwright spec through qa/browser/harness.cjs. SKIPPED (ok, not a failure) if tooling is absent."""
    spec = cfg.get("browser_spec")
    if not spec:
        return _check("browser-spec", False, True, "SKIPPED — no browser_spec configured for this target")
    modules = os.environ.get("DEPLOY_PLAYWRIGHT_MODULES") or os.path.join(qa_dir, "browser", "node_modules")
    if not os.path.isdir(os.path.join(modules, "playwright")):
        return _check("browser-spec", False, True, "SKIPPED — Playwright is not installed (cd qa/browser && npm ci && npm run install-browser)")
    cmd = ["node", os.path.join(qa_dir, "browser", "harness.cjs"), os.path.join(qa_dir, "browser", "specs", spec),
           "--url", cfg["base_url"].rstrip("/"), "--out", out_dir]
    try:
        p = run(cmd, capture_output=True, text=True, timeout=180, env={**os.environ, "NODE_PATH": modules})
    except Exception as e:
        return _check("browser-spec", False, False, f"{spec}: could not run — {type(e).__name__}")
    last = [l for l in (p.stdout or "").splitlines() if l.strip()]
    result = next((l for l in reversed(last) if l.startswith("RESULT=")), f"exit {p.returncode}")
    first = next((l for l in last if l.startswith("run1")), "")
    return _check("browser-spec", False, p.returncode == 0, f"{spec}: {result} {first}".strip())


def summary(checks):
    crit = [c["name"] for c in checks if not c["ok"] and c["critical"]]
    warn = [c["name"] for c in checks if not c["ok"] and not c["critical"]]
    s = f"{sum(c['ok'] for c in checks)}/{len(checks)} checks pass"
    if crit: s += " · CRITICAL failed: " + ", ".join(crit)
    if warn: s += " · non-critical failed: " + ", ".join(warn)
    return s


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from deploy_targets import load_target
    qa = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    t = load_target(sys.argv[1], sys.argv[2], os.path.dirname(qa))
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    checks = run_smoke(t["smoke"], browser=(lambda: browser_check(qa, t["smoke"], os.path.join(os.path.dirname(out), "browser"))) if out else None)
    for c in checks:
        print(f"{'✓' if c['ok'] else '✗'} {'CRITICAL' if c['critical'] else 'warn    '} {c['name']}: {c['detail']}")
    print(summary(checks))
    if out:
        json.dump(checks, open(out, "w"), indent=2)
    sys.exit(1 if any(not c["ok"] and c["critical"] for c in checks) else 0)
