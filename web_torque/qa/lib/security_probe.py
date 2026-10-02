#!/usr/bin/env python3
"""Optional live probe for the security audit — evidence only, strictly limited:

  • ONLY http://localhost:<port> (or 127.0.0.1). Any other host is refused in code, before any request, and again per request.
  • ONLY GET requests are sent as probes. The single exception is POST /api/v1/auth/login to obtain the dev test accounts' tokens.
  • No fuzzing, no brute force: one request per (finding, role); at most 4 logins per run (limit is 5/min); at most MAX_REQUESTS probes.
  • No redirects are followed and no proxy is used, so a request can never leave the machine.

What is probed: the `Request:` line of every CONFIRMED finding in the agent's report (GET only), plus every deterministic HIGH
R-ADMIN / R-UNAUTH / R-AUTH-WEAKENED candidate on a GET route (as anonymous and as each role that must not have access).
Outcome per request: granted (2xx) · denied (401/403) · inconclusive (anything else, e.g. 404 for an id that does not exist).

Usage: security_probe.py <base-url> <report.md> <candidates.json> <inventory.json> <out.json>
"""
from __future__ import annotations

import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import security_report  # noqa: E402

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_REQUESTS, MAX_LOGINS = 40, 4
# dev-database test accounts (same ones the app-explorer agent uses); override with PROBE_ACCOUNTS='{"customer":["email","password"],…}'
ACCOUNTS = {
    "admin": ("9999999999@admin.torqe.in", "admin123!"),
    "customer": ("customer@test.com", "customer123!"),
    "provider": ("provider@test.com", "provider123!"),
    "driver": ("driver@test.com", "driver123!"),
}


class NotLocal(ValueError):
    pass


def assert_local(url: str) -> str:
    """Refuse anything that is not plain http on this machine. Returns the normalised base URL."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "http": raise NotLocal(f"refusing {url!r}: only http://localhost:<port> may be probed")
    if (u.hostname or "").lower() not in LOCAL_HOSTS: raise NotLocal(f"refusing host {u.hostname!r}: the probe only ever targets localhost")
    if u.username or u.password: raise NotLocal("refusing a URL with credentials")
    return f"http://{u.netloc}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a redirect could point at another host — never follow
        return None


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _send(method: str, url: str, headers: dict, body: bytes | None = None, timeout: float = 10) -> tuple[int, bytes]:
    assert_local(url)
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with _opener.open(req, timeout=timeout) as r: return r.status, r.read(4096)
    except urllib.error.HTTPError as e:
        return e.code, e.read(4096)


def get(base: str, path: str, token: str | None) -> int:
    """The ONLY way a probe request is sent: GET, local, no body."""
    if not path.startswith("/") or "://" in path: raise NotLocal(f"refusing path {path!r}")
    status, _ = _send("GET", assert_local(base) + path, {"Authorization": f"Bearer {token}"} if token else {})
    return status


def login(base: str, email: str, password: str) -> tuple[str | None, int]:
    status, body = _send("POST", assert_local(base) + "/api/v1/auth/login", {"Content-Type": "application/json"},
                         json.dumps({"email": email, "password": password}).encode())
    try: return (json.loads(body).get("access_token") if status == 200 else None), status
    except ValueError: return None, status


def outcome(status: int) -> str:
    return "granted" if 200 <= status < 300 else "denied" if status in (401, 403) else "inconclusive"


def concrete(path: str) -> str:
    """/admin/disputes/{dispute_id} → /admin/disputes/1 (ids are placeholders; a 404 is recorded as inconclusive)."""
    return re.sub(r"\{[^}]+\}", "1", path.split("?")[0])


def _route_for(method: str, path: str, inventory: list[dict]) -> dict | None:
    want = [s for s in path.split("?")[0].strip("/").split("/")]
    for r in inventory:
        segs = r["path"].strip("/").split("/")
        if r["method"] == method and len(segs) == len(want) and all(s.startswith("{") or s == w or w.startswith("{") for s, w in zip(segs, want)): return r
    return None


def plan(report: str, candidates: dict, inventory: list[dict]) -> tuple[list[dict], list[str]]:
    """[(finding|candidate, role, path)] to send, and the reasons for everything that is deliberately NOT sent."""
    todo, skipped, seen = [], [], set()
    def add(ref_key, ref, role, path):
        key = (role, path)
        if key in seen: return
        seen.add(key); todo.append({ref_key: ref, "role": role, "method": "GET", "path": concrete(path)})
    for b in security_report.parse_findings(report):
        f = b["fields"]; fid = f.get("Finding", "?")
        if f.get("Status") != "CONFIRMED": continue
        m = security_report.REQUEST.match(f.get("Request", ""))
        if not m: skipped.append(f"{fid}: no request to send ({f.get('Request', '')[:40]})"); continue
        if m[1] != "GET": skipped.append(f"{fid}: {m[1]} is never sent — the probe is GET-only"); continue
        if m[3] != "anonymous" and m[3] not in ACCOUNTS: skipped.append(f"{fid}: no dev test account for role {m[3]}"); continue
        if _route_for("GET", m[2], inventory) is None: skipped.append(f"{fid}: {m[2]} is not a GET route in the inventory"); continue
        add("finding", fid, m[3], m[2])
    for c in candidates["candidates"]:
        if c["rule"] not in ("R-ADMIN", "R-UNAUTH", "R-AUTH-WEAKENED") or not c.get("route", "").startswith("GET "): continue
        path = c["route"].split(" ", 1)[1]
        for role in ["anonymous"] + ([r for r in ACCOUNTS if r != "admin"] if "/admin/" in path else []):
            add("candidate", c["id"], role, path)
    if len(todo) > MAX_REQUESTS:
        skipped.append(f"{len(todo) - MAX_REQUESTS} request(s) over the {MAX_REQUESTS}-request cap were not sent"); todo = todo[:MAX_REQUESTS]
    return todo, skipped


def run(base: str, report: str, candidates: dict, inventory: list[dict], accounts: dict | None = None, pause: float = 0.2) -> dict:
    base = assert_local(base)
    accounts = accounts or ACCOUNTS
    try: alive = get(base, "/health", None) == 200
    except (OSError, urllib.error.URLError): alive = False
    if not alive: return {"base": base, "skipped": f"API not reachable at {base}/health — probing skipped", "results": [], "not_sent": [], "roles_used": []}
    todo, skipped = plan(report, candidates, inventory)
    tokens, logins, results = {}, 0, []
    for role in sorted({t["role"] for t in todo} - {"anonymous"}):
        if logins >= MAX_LOGINS: skipped.append(f"login cap ({MAX_LOGINS}) reached — {role} not probed"); continue
        logins += 1
        tok, status = login(base, *accounts[role])
        if tok: tokens[role] = tok
        else: skipped.append(f"login as {role} failed with HTTP {status} — its requests were not sent")
    for t in todo:
        if t["role"] != "anonymous" and t["role"] not in tokens: continue
        try: status = get(base, t["path"], tokens.get(t["role"]))
        except (OSError, urllib.error.URLError) as e:
            skipped.append(f"GET {t['path']} as {t['role']}: {type(e).__name__}"); continue
        results.append({**t, "status": status, "outcome": outcome(status)})
        time.sleep(pause)
    return {"base": base, "skipped": None, "results": results, "not_sent": skipped, "roles_used": sorted(tokens), "logins": logins}


if __name__ == "__main__":
    base, report, cand, inv, out = sys.argv[1:6]
    try: assert_local(base)
    except NotLocal as e:
        print(f"PROBE=refused"); print(str(e), file=sys.stderr); sys.exit(2)
    accounts = {k: tuple(v) for k, v in json.loads(os.environ["PROBE_ACCOUNTS"]).items()} if os.environ.get("PROBE_ACCOUNTS") else None
    res = run(base, open(report).read(), json.load(open(cand)), json.load(open(inv)), accounts)
    json.dump(res, open(out, "w"), indent=1)
    if res["skipped"]: print("PROBE=skipped"); print(f"NOTE={res['skipped']}")
    else:
        r = res["results"]
        print("PROBE=done")
        print(f"NOTE={len(r)} GET request(s) to {res['base']} — {sum(x['outcome'] == 'granted' for x in r)} granted, {sum(x['outcome'] == 'denied' for x in r)} denied, "
              f"{sum(x['outcome'] == 'inconclusive' for x in r)} inconclusive; {len(res['not_sent'])} not sent")
        for x in r: print(f"  {x.get('finding') or x.get('candidate')}: GET {x['path']} as {x['role']} → {x['status']} ({x['outcome']})")
        for s in res["not_sent"]: print(f"  not sent: {s}")
