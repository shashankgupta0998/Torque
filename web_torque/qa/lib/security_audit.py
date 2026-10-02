#!/usr/bin/env python3
"""Deterministic layer of the security audit: route inventory + rule checks + config checks → numbered candidates.

Usage: security_audit.py <web_torque dir to audit> --out <run dir> [--allowlist <json>] [--baseline <inventory.json>] [--rules R-ADMIN,R-KYC-CUSTOMER]
Writes  <out>/inventory.json   every route with its resolved auth chain
        <out>/candidates.json  {candidates:[{id:C1,…}], notes, known_gaps, routes, public_ok}
        <out>/candidates.md    the same for the agent (table + route inventory + known-gap status)
Prints  KEY=VALUE lines (ROUTES, CANDIDATES, HIGH, MEDIUM, LOW). No secret value is ever written in full.
"""
from __future__ import annotations

import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import security_config, security_routes, security_rules  # noqa: E402

DEFAULT_ALLOW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "security-auditor", "public-allowlist.json")


def group_low_secrets(found: list[dict]) -> list[dict]:
    """Key-like values under tests/, docs/, *.md are almost always fixtures: one LOW candidate instead of one per line."""
    low = [f for f in found if f["rule"] == "C-COMMITTED-SECRET" and f["severity"] == "LOW"]
    if len(low) < 2: return found
    rest = [f for f in found if f not in low]
    rest.append({"rule": "C-COMMITTED-SECRET", "severity": "LOW", "file": low[0]["file"], "line": low[0]["line"],
                 "title": f"{len(low)} key-like values in tests/docs (probably fixtures)",
                 "detail": "; ".join(f"{x['file']}:{x['line']} {x['detail'].split(' is in ')[0]}" for x in low[:12])})
    return rest


def audit(root: str, allowlist: str = DEFAULT_ALLOW, baseline: str | None = None, rules: list[str] | None = None) -> tuple[dict, list[dict], list[str]]:
    routes = security_routes.inventory(root)
    allow = security_rules.load_allowlist(allowlist)
    base = json.load(open(baseline)) if baseline else None
    r_found, notes = security_rules.run_all(root, routes, allow, base)
    c_found, raw = security_config.run_all(root)
    gaps = security_config.known_gaps(root, c_found)
    found = [dict(f, route=f.get("route", "")) for f in r_found + group_low_secrets(c_found)]
    if rules: found = [f for f in found if f["rule"] in rules]
    found.sort(key=lambda f: (security_rules.SEV_ORDER[f["severity"]], f["file"], f["line"], f["rule"]))
    for i, f in enumerate(found, 1): f["id"] = f"C{i}"
    public_ok = [f"{r['method']} {r['path']}" for r in routes if not r["authenticated"] and security_rules.allowlisted(r, allow)]
    return {"candidates": found, "notes": notes, "known_gaps": gaps, "routes": len(routes), "public_ok": public_ok}, routes, raw


def to_markdown(result: dict, routes: list[dict]) -> str:
    c = result["candidates"]
    md = ["# Security audit — deterministic candidates", "",
          f"{result['routes']} routes · {len(c)} candidates (" + " · ".join(f"{s} {sum(x['severity'] == s for x in c)}" for s in ("HIGH", "MEDIUM", "LOW")) + ")",
          "A candidate is a place the static checks could not prove safe. It is NOT a verdict.", "",
          "| # | Priority | Rule | Route / subject | Where | What the static check saw |", "|---|---|---|---|---|---|"]
    md += [f"| {x['id']} | {x['severity']} | {x['rule']} | {x['route'] or x['title']} | `{x['file']}:{x['line']}` | {(x['title'] + ' — ' if x['route'] else '') + x['detail']} |".replace("\n", " ") for x in c]
    md += ["", "## Known gaps from the pilot notes — status in THIS code", "", "| Gap | Status | Evidence |", "|---|---|---|"]
    md += [f"| {g['gap']} | {g['status']} | {g['evidence']} |" for g in result["known_gaps"]]
    md += ["", "## Public by design (on the allowlist — do not report as unprotected)", ""] + [f"- {p}" for p in result["public_ok"]]
    if result["notes"]: md += ["", "## Notes", ""] + [f"- {n}" for n in result["notes"]]
    md += ["", "## Route inventory", "", security_routes.table(routes), ""]
    return "\n".join(md)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root"); ap.add_argument("--out", required=True); ap.add_argument("--allowlist", default=DEFAULT_ALLOW)
    ap.add_argument("--baseline"); ap.add_argument("--rules", default="")
    a = ap.parse_args()
    result, routes, _raw = audit(a.root, a.allowlist, a.baseline, [r for r in a.rules.split(",") if r] or None)
    os.makedirs(a.out, exist_ok=True)
    json.dump(routes, open(os.path.join(a.out, "inventory.json"), "w"), indent=1)
    json.dump(result, open(os.path.join(a.out, "candidates.json"), "w"), indent=1)
    open(os.path.join(a.out, "candidates.md"), "w").write(to_markdown(result, routes))
    c = result["candidates"]
    print(f"ROUTES={result['routes']}"); print(f"CANDIDATES={len(c)}")
    for s in ("HIGH", "MEDIUM", "LOW"): print(f"{s}={sum(x['severity'] == s for x in c)}")
    print(f"NOTES={len(result['notes'])}")
