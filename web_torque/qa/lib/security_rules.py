#!/usr/bin/env python3
"""Authorization rule checks over the route inventory (security_routes.py) — deterministic, static.

Each rule yields CANDIDATES {rule, severity HIGH|MEDIUM|LOW, file, line, route, title, detail}. A candidate is a place
the code must be read, not a verdict: the security-auditor agent confirms or dismisses each one.

  R-UNAUTH            no auth dependency and not on the public allowlist                                   HIGH
  R-ADMIN             /admin/* route whose Depends chain is not admin-only                                 HIGH
  R-HOLD-SLOT         a hold-slot endpoint exists (ARCH-017)                                               HIGH
  R-WEBHOOK-SIG       webhook that processes the payload without (or before) verifying a signature         HIGH
  R-WEBHOOK-EMPTY     webhook HMAC keyed by a secret that defaults to "" and is never checked for empty    HIGH
  R-AUTH-WEAKENED     (with a baseline) a route lost authentication, a role restriction or a KYC gate      HIGH
  R-KYC-CUSTOMER      customer route (not /auth/*, /kyc/*) without require_kyc_verified (ARCH-002)         MEDIUM
  R-KYC-DRIVER        /driver/tasks/* without require_driver_kyc_cleared (ARCH-003)                        MEDIUM
  R-ANYROLE           authenticated route with no role restriction at all and no KYC gate                  MEDIUM
  R-OWNERSHIP         handler takes an id and shows no check that it belongs to the caller                 MEDIUM
  R-WEBHOOK-IDEMPOTENCY  webhook with no visible already-processed check (ARCH-016)                        MEDIUM
  R-UNRESOLVED        a Depends(...) the inventory could not resolve                                       MEDIUM
  R-INLINE-ROLE       role checks inside handlers/services instead of Depends (ARCH-001) — one per file    LOW
"""
from __future__ import annotations

import ast, fnmatch, glob, json, os, re

from security_config import settings_fields

SEV_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
API = "/api/v1"


def _c(rule, sev, r, title, detail) -> dict:
    return {"rule": rule, "severity": sev, "file": r["file"], "line": r["line"], "route": f"{r['method']} {r['path']}", "title": title, "detail": detail}


# ── public allowlist ────────────────────────────────────────────────────────────────────────────────

def load_allowlist(path: str) -> list[dict]:
    entries = json.load(open(path))["public"]
    for e in entries:
        if not e.get("reason", "").strip(): raise ValueError(f"allowlist entry {e.get('method')} {e.get('path')} has no reason")
        if "/admin" in e["path"]: raise ValueError(f"allowlist entry {e['path']}: admin paths can never be public")
        if e["method"] not in ("GET", "POST", "PUT", "PATCH", "DELETE"): raise ValueError(f"allowlist entry {e['path']}: bad method")
    return entries


def _path_match(pattern: str, path: str) -> bool:
    """`*` matches exactly one path segment ({param} or literal) — never a `/`."""
    ps, xs = pattern.strip("/").split("/"), path.strip("/").split("/")
    return len(ps) == len(xs) and all(p == "*" or fnmatch.fnmatchcase(x, p) for p, x in zip(ps, xs))


def allowlisted(route: dict, allow: list[dict]) -> dict | None:
    return next((e for e in allow if e["method"] == route["method"] and _path_match(e["path"], route["path"])), None)


# ── route rules ─────────────────────────────────────────────────────────────────────────────────────

def is_customer_route(r: dict) -> bool:
    return r["path"].startswith(f"{API}/customers/") or r["roles"] == ["customer"] or r["effective_roles"] == ["customer"]


def _kyc_exempt(path: str) -> bool:
    return path.startswith((f"{API}/auth/", f"{API}/kyc/"))


def check_routes(routes: list[dict], allow: list[dict]) -> tuple[list[dict], list[str]]:
    out, notes = [], []
    for r in routes:
        entry = allowlisted(r, allow)
        if r["unresolved"]:
            out.append(_c("R-UNRESOLVED", "MEDIUM", r, "Auth dependency could not be resolved statically", "unknown Depends: " + ", ".join(r["unresolved"]) + " — the route's protection is not established"))
        if not r["authenticated"]:
            if entry is None:
                out.append(_c("R-UNAUTH", "HIGH", r, "Route has no auth dependency and is not on the public allowlist",
                              f"handler {r['handler']}() has no Depends that reaches get_current_user; dependencies seen: {', '.join(r['deps']) or 'none'}"))
        elif entry is not None:
            notes.append(f"allowlist entry {entry['method']} {entry['path']} matches an AUTHENTICATED route ({r['file']}:{r['line']}) — the entry can be removed")
        if "/admin/" in r["path"] + "/" and r["roles"] != ["admin"]:
            who = "anyone" if not r["authenticated"] else ("any authenticated user" if r["roles"] is None else "roles " + ", ".join(r["roles"]))
            inline = f"; an inline check in the handler leaves {', '.join(r['effective_roles'])}" if r["effective_roles"] else ("; the handler has a role test mixed with other conditions" if r["inline_roles"] else "")
            out.append(_c("R-ADMIN", "HIGH", r, "Admin route is not admin-only by Depends", f"Depends chain admits {who}{inline}; expected Depends(require_role(\"admin\"))"))
        if re.search(r"hold[-_]slot", r["path"]):
            out.append(_c("R-HOLD-SLOT", "HIGH", r, "A hold-slot endpoint exists (ARCH-017)", "the slot soft-lock must be server-side only, inside POST /bookings"))
        if not r["authenticated"]: continue
        if r["path"].startswith(f"{API}/driver/tasks") and not r["driver_kyc_gate"]:
            out.append(_c("R-KYC-DRIVER", "MEDIUM", r, "Driver task route without require_driver_kyc_cleared (ARCH-003)", f"dependencies: {', '.join(r['deps'])}"))
        if _kyc_exempt(r["path"]) or r["kyc_gate"]: continue
        eff = r["effective_roles"]
        if is_customer_route(r):
            out.append(_c("R-KYC-CUSTOMER", "MEDIUM", r, "Customer route without require_kyc_verified (ARCH-002)",
                          f"dependencies: {', '.join(r['deps'])}; a customer whose kyc_status is not 'verified' is not stopped by Depends"))
        elif eff is not None and "customer" in eff:
            out.append(_c("R-KYC-CUSTOMER", "MEDIUM", r, "Mixed-role route: the customer branch has no KYC gate (ARCH-002)",
                          f"roles admitted: {', '.join(eff)}; dependencies: {', '.join(r['deps'])}"))
        elif r["roles"] is None and eff is None and "/admin/" not in r["path"]:      # admin paths are already R-ADMIN
            out.append(_c("R-ANYROLE", "MEDIUM", r, "Authenticated route with no role restriction and no KYC gate",
                          f"any logged-in user of any role (including a customer without KYC) can call {r['handler']}(); dependencies: {', '.join(r['deps'])}"))
    for e in allow:
        if not any(e["method"] == r["method"] and _path_match(e["path"], r["path"]) for r in routes):
            notes.append(f"stale allowlist entry: {e['method']} {e['path']} matches no route")
    return out, notes


def check_ownership(routes: list[dict]) -> list[dict]:
    """Handlers that take an id (path parameter or body field) and show no visible check tying it to the caller.
    Heuristic by design: these are 'needs ownership check' candidates for the agent, not confirmed bugs."""
    out = []
    for r in routes:
        if not r["authenticated"] or not r["id_refs"] or r["scoped"]: continue
        eff = r["effective_roles"] if r["effective_roles"] is not None else r["roles"]
        if eff is not None and set(eff) <= {"admin", "expert"}: continue        # platform-wide roles own nothing; they may address any id
        out.append(_c("R-OWNERSHIP", "MEDIUM", r, f"Needs ownership check: {', '.join(r['id_refs'])}",
                      f"{r['handler']}() (lines {r['handler_line']}–{r['end_line']}) uses {', '.join(r['id_refs'])} but no comparison with the caller's id/provider_id "
                      f"and no verify/owner-style call was found in the handler; read the service/repository it calls"))
    return out


def check_inline_roles(root: str, routes: list[dict]) -> list[dict]:
    """ARCH-001: role checks in handlers or services instead of Depends — one LOW candidate per file."""
    by_file: dict[str, list[str]] = {}
    for r in routes:
        for c in r["inline_roles"]:
            by_file.setdefault(r["file"], []).append(f"L{c['line']} {r['method']} {r['path']} ({c['kind']}{': ' + ','.join(c['roles']) if c['roles'] else ''})")
    for path in sorted(glob.glob(os.path.join(root, "app", "services", "**", "*.py"), recursive=True)):
        rel = os.path.relpath(path, root)
        for n in ast.walk(ast.parse(open(path).read())):
            if isinstance(n, ast.Compare) and any(isinstance(x, ast.Attribute) and x.attr == "role" and isinstance(x.value, ast.Name) and re.search(r"user|actor|admin|driver|customer", x.value.id)
                                                  for x in [n.left, *n.comparators]):
                by_file.setdefault(rel, []).append(f"L{n.lineno} role comparison in a service")
    out = []
    for f, items in sorted(by_file.items()):
        items = sorted(set(items), key=lambda s: int(re.match(r"L(\d+)", s).group(1)))
        first = int(re.match(r"L(\d+)", items[0]).group(1))
        out.append({"rule": "R-INLINE-ROLE", "severity": "LOW", "file": f, "line": first, "route": "", "title": f"{len(items)} role check(s) inside {'services' if '/services/' in f else 'handlers'} instead of Depends (ARCH-001)",
                    "detail": "; ".join(items[:14]) + (f"; … +{len(items) - 14} more" if len(items) > 14 else "")})
    return out


# ── webhooks ────────────────────────────────────────────────────────────────────────────────────────

VERIFY = re.compile(r"verify.*signature|verify_signature|verify_webhook|compare_digest", re.I)
ALREADY = re.compile(r"exists|idempot|already|duplicate|processed", re.I)


def _call_name(n: ast.Call) -> str:
    f = n.func
    return f"{getattr(f.value, 'id', getattr(f.value, 'attr', ''))}.{f.attr}" if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def _helper_guards_empty(root: str, fname: str, arg_index: int) -> bool | None:
    """Does helper `fname` (in app/integrations or app/core) reject an empty secret? None = helper not found."""
    for path in glob.glob(os.path.join(root, "app", "integrations", "*.py")) + glob.glob(os.path.join(root, "app", "core", "*.py")):
        for fn in [n for n in ast.walk(ast.parse(open(path).read())) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == fname]:
            params = [a.arg for a in fn.args.args]
            if arg_index >= len(params): return None
            p = params[arg_index]
            return any(isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not) and getattr(n.operand, "id", "") == p for n in ast.walk(fn))
    return None


def check_webhooks(root: str, routes: list[dict]) -> list[dict]:
    out, fields, trees = [], settings_fields(root), {}
    for r in routes:
        if "/webhooks/" not in r["path"] or r["method"] == "GET": continue
        tree = trees.setdefault(r["file"], ast.parse(open(os.path.join(root, r["file"])).read()))
        fn = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == r["handler"] and n.lineno == r["handler_line"])
        calls = sorted([n for n in ast.walk(fn) if isinstance(n, ast.Call)], key=lambda n: (n.lineno, n.col_offset))
        verify = [n for n in calls if VERIFY.search(_call_name(n))]
        process = [n for n in calls if _call_name(n) == "request.json" or re.search(r"(_service|_repo|^db)\.", _call_name(n)) or _call_name(n) in ("request.form",)]
        enforced = any(isinstance(n, ast.If) and any(isinstance(c, ast.Call) and VERIFY.search(_call_name(c)) for c in ast.walk(n.test)) and any(isinstance(x, ast.Raise) for s in n.body for x in ast.walk(s))
                       for n in ast.walk(fn))
        if not verify:
            out.append(_c("R-WEBHOOK-SIG", "HIGH", r, "Webhook does not verify a signature", f"{r['handler']}() has no signature/HMAC verification call before it processes the payload"))
            continue
        if process and process[0].lineno < verify[0].lineno:
            out.append(_c("R-WEBHOOK-SIG", "HIGH", r, "Webhook processes the payload before verifying the signature",
                          f"first processing call `{_call_name(process[0])}` at line {process[0].lineno} precedes the verification at line {verify[0].lineno}"))
        if not enforced:
            out.append(_c("R-WEBHOOK-SIG", "HIGH", r, "Signature check result is not enforced", f"no `if not <verify>: raise` around the verification at line {verify[0].lineno}"))
        # secret used for the HMAC: settings.X passed to the verify helper or to hmac.new
        for n in calls:
            name = _call_name(n)
            if not (VERIFY.search(name) or name.endswith(".new")): continue
            for i, a in enumerate(n.args):
                for x in ast.walk(a):
                    if not (isinstance(x, ast.Attribute) and getattr(x.value, "id", "") == "settings"): continue
                    secret, f = x.attr, fields.get(x.attr)
                    if f is None or f["required"] or f["validated"] or f["default"] != "": continue
                    in_handler = any(isinstance(u, ast.UnaryOp) and isinstance(u.op, ast.Not) and isinstance(u.operand, ast.Attribute) and u.operand.attr == secret for u in ast.walk(fn))
                    in_helper = _helper_guards_empty(root, name.split(".")[-1], i) if VERIFY.search(name) and not name.endswith("compare_digest") else None
                    if in_handler or in_helper: continue
                    c = _c("R-WEBHOOK-EMPTY", "HIGH", r, f"Webhook signature is forgeable when {secret} is unset",
                           f"{secret} defaults to \"\" (app/config.py:{f['line']}) with no validator, and neither {r['handler']}() nor the verify helper rejects an empty secret — "
                           f"with an empty key anyone can compute a valid HMAC for any body (line {n.lineno})")
                    c["line"] = n.lineno
                    if not any(o["rule"] == "R-WEBHOOK-EMPTY" and o["route"] == c["route"] for o in out): out.append(c)
        if not any(ALREADY.search(_call_name(n)) for n in calls):
            out.append(_c("R-WEBHOOK-IDEMPOTENCY", "MEDIUM", r, "No visible already-processed check in the webhook handler (ARCH-016)",
                          f"{r['handler']}() calls no *exists/*already/*idempot* function before writing; check whether the service it calls is idempotent"))
    return out


# ── baseline diff ───────────────────────────────────────────────────────────────────────────────────

def diff_inventories(base: list[dict], new: list[dict]) -> list[dict]:
    """Routes whose protection got weaker than in the baseline inventory (e.g. origin/main)."""
    old, out = {(r["method"], r["path"]): r for r in base}, []
    for r in new:
        b = old.get((r["method"], r["path"]))
        if b is None: continue
        lost = []
        if b["authenticated"] and not r["authenticated"]: lost.append("authentication")
        if b["roles"] is not None and r["authenticated"] and (r["roles"] is None or not set(r["roles"]) <= set(b["roles"])):
            lost.append(f"role restriction ({', '.join(b['roles'])} → {', '.join(r['roles']) if r['roles'] else 'any authenticated user'})")
        if b["kyc_gate"] and not r["kyc_gate"]: lost.append("require_kyc_verified")
        if b["driver_kyc_gate"] and not r["driver_kyc_gate"]: lost.append("require_driver_kyc_cleared")
        if lost: out.append(_c("R-AUTH-WEAKENED", "HIGH", r, "Route protection is weaker than in the baseline", "lost: " + "; ".join(lost)))
    return out


def run_all(root: str, routes: list[dict], allow: list[dict], baseline: list[dict] | None = None) -> tuple[list[dict], list[str]]:
    found, notes = check_routes(routes, allow)
    found += check_webhooks(root, routes) + check_ownership(routes) + check_inline_roles(root, routes)
    if baseline is not None: found += diff_inventories(baseline, routes)
    return found, notes
