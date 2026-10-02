#!/usr/bin/env python3
"""Independent checks on the security-auditor's report, and conversion into a qa/findings file for ticket-triager.
The agent's word is not enough: nothing is saved as a valid findings file unless every check here passes.

  security_report.py check <report.md> <candidates.json> <audited web_torque dir>
      every candidate has exactly one verdict (CONFIRMED / SUSPECTED / DISMISSED) with a reason · a dismissed HIGH candidate
      cites file:line evidence · every CONFIRMED/SUSPECTED verdict points at a finding block that lists it · every finding
      block is complete and consistent (Status ⇔ Confidence, severity S1–S3, parsable Request) · every `file:line` cited
      anywhere exists · no secret value appears unmasked · no allowlisted public route is reported as unprotected
  security_report.py findings <report.md> <out.md> --label L --sha S --routes N --candidates N --probe-note "…" [--probe probe.json]
      writes the findings file in the format app-explorer produces and ticket-triager consumes; live-probe results are added
      as evidence, and a CONFIRMED finding whose every probe was denied is downgraded to SUSPECTED.
"""
from __future__ import annotations

import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import security_config  # noqa: E402

HEADING = "## 🔐 Security audit"
VERDICTS = ("CONFIRMED", "SUSPECTED", "DISMISSED")
ROLES = ("anonymous", "customer", "provider", "driver", "admin", "expert")
FIELDS = ("Finding", "Candidates", "Status", "Where", "Request", "Steps", "Expected", "Actual", "Evidence", "Impact", "Fix", "Spec ref", "Confidence")
CITE = re.compile(r"`?((?:[\w.\-]+/)*[\w.\-]+\.(?:py|json|md|example|tsx?|jsx?|sh|ini|txt|ya?ml|toml|cfg|env)):(\d+)")
BLOCK = re.compile(r"^### \[(BUG|FEAT)\] (S[123]) — (.+)$", re.M)
ROW = re.compile(r"^\|\s*(C\d+)\s*\|\s*([A-Z]+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*(.*?)\s*\|\s*$", re.M)
REQUEST = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/\S*)(?: [^\n]*?)? as (?:an? )?(anonymous|customer|provider|driver|admin|expert)\b")


def parse_verdicts(text: str) -> list[dict]:
    return [{"id": m[0], "verdict": m[1], "severity": m[2], "finding": m[3], "reason": m[4]} for m in ROW.findall(text)]


def parse_findings(text: str) -> list[dict]:
    """Finding blocks: `### [BUG] S1 — title` followed by `- Field: value` bullets."""
    out, ms = [], list(BLOCK.finditer(text))
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        nxt = re.search(r"^#{1,3} (?!\[)", text[m.end():end], re.M)          # stop at the next non-finding heading
        body = text[m.end(): m.end() + nxt.start() if nxt else end]
        fields = {k.strip(): v.strip() for k, v in re.findall(r"^- ([A-Za-z ]+?):[ \t]*(.*(?:\n(?!- [A-Za-z ]+?:|#).*)*)", body, re.M)}
        out.append({"kind": m[1], "severity": m[2], "title": m[3].strip(), "fields": fields, "start": m.start(), "end": m.end() + len(body)})
    return out


def cited(text: str) -> list[tuple[str, int]]:
    return sorted({(f, int(n)) for f, n in CITE.findall(text)})


def missing_citations(text: str, root: str) -> list[str]:
    bad, index = [], None
    for f, n in cited(text):
        p = os.path.join(root, f)
        if not os.path.isfile(p) and "/" not in f:                       # bare `bookings.py:100` — accept when the basename is unique in the app
            if index is None:
                index = {}
                for d, dirs, files in os.walk(root):
                    dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", ".venv", "runs", "__pycache__")]
                    for x in files: index.setdefault(x, []).append(os.path.join(d, x))
            hits = index.get(f, [])
            if len(hits) == 1: p = hits[0]
            elif len(hits) > 1: bad.append(f"{f}:{n} — ambiguous file name ({len(hits)} files), cite the path"); continue
        if not os.path.isfile(p): bad.append(f"{f}:{n} — file does not exist"); continue
        lines = sum(1 for _ in open(p, errors="replace"))
        if n < 1 or n > lines: bad.append(f"{f}:{n} — file has only {lines} lines")
    return bad


def _shape(path: str) -> str:
    """/api/v1/providers/{provider_id}/slots and /api/v1/providers/7/slots → the same shape."""
    return re.sub(r"\{[^}]+\}|(?<=/)\d+(?=/|$)", "{}", path.split("?")[0].rstrip("/"))


def public_false_alarms(blocks: list[dict], public_ok: list[str]) -> list[tuple[dict, str]]:
    """Findings that call an allowlisted public route unprotected (anonymous Request + a 'no auth' title)."""
    out = []
    for b in blocks:
        m = REQUEST.match(b["fields"].get("Request", ""))
        if not (m and m[3] == "anonymous" and re.search(r"no auth|unauthenticated|unprotected|missing auth|without auth|publicly accessible", b["title"], re.I)): continue
        out += [(b, p) for p in public_ok if p.split(" ", 1)[0] == m[1] and _shape(p.split(" ", 1)[1]) == _shape(m[2])]
    return out


def check(text: str, cand: dict, root: str, raw_secrets: list[str]) -> list[str]:
    bad, cands = [], {c["id"]: c for c in cand["candidates"]}
    if HEADING not in text: return [f"report has no '{HEADING}' heading"]
    rows, blocks = parse_verdicts(text), parse_findings(text)
    by_f = {}
    for b in blocks:
        f = b["fields"]; fid = f.get("Finding", "")
        if not re.fullmatch(r"F\d+", fid): bad.append(f"finding '{b['title'][:40]}': missing or malformed `- Finding: F<n>`"); continue
        if fid in by_f: bad.append(f"{fid}: used by two finding blocks")
        by_f[fid] = b
        for k in FIELDS:
            if not f.get(k): bad.append(f"{fid}: field '{k}' missing or empty")
        st, conf = f.get("Status", ""), f.get("Confidence", "")
        if st not in ("CONFIRMED", "SUSPECTED"): bad.append(f"{fid}: Status must be CONFIRMED or SUSPECTED, got '{st[:20]}'")
        if (st == "CONFIRMED") != (conf == "high") or conf not in ("high", "medium"):
            bad.append(f"{fid}: Status {st} needs Confidence {'high' if st == 'CONFIRMED' else 'medium'}, got '{conf[:20]}'")
        if not CITE.search(f.get("Where", "")): bad.append(f"{fid}: Where cites no file:line")
        if st == "CONFIRMED" and not CITE.search(f.get("Evidence", "")): bad.append(f"{fid}: a CONFIRMED finding needs file:line evidence of the traced code path")
        req = f.get("Request", "")
        m = REQUEST.match(req)
        if not (req.lower().startswith("n/a") or (m and m[3] in ROLES)):
            bad.append(f"{fid}: Request must be '<METHOD> <path> as <{'|'.join(ROLES)}>' or 'n/a — <why>', got '{req[:50]}'")
        ids = re.findall(r"C\d+", f.get("Candidates", ""))
        for c in ids:
            if c not in cands: bad.append(f"{fid}: lists {c}, which is not a candidate")
    seen = [r["id"] for r in rows]
    for cid, c in cands.items():
        mine = [r for r in rows if r["id"] == cid]
        if not mine: bad.append(f"{cid} ({c['severity']} {c['rule']}): no verdict row — every candidate must be confirmed, suspected or dismissed"); continue
        if len(mine) > 1: bad.append(f"{cid}: {len(mine)} verdict rows"); continue
        r = mine[0]
        if r["verdict"] not in VERDICTS: bad.append(f"{cid}: verdict '{r['verdict']}' is not one of {'/'.join(VERDICTS)}"); continue
        if len(r["reason"]) < 12: bad.append(f"{cid}: verdict has no reason")
        if r["verdict"] == "DISMISSED":
            if c["severity"] == "HIGH" and not CITE.search(r["reason"]): bad.append(f"{cid}: a HIGH candidate can only be dismissed with file:line evidence in the reason")
            continue
        b = by_f.get(r["finding"])
        if b is None: bad.append(f"{cid}: {r['verdict']} but its Finding '{r['finding']}' has no finding block"); continue
        if cid not in re.findall(r"C\d+", b["fields"].get("Candidates", "")): bad.append(f"{cid}: points at {r['finding']}, whose Candidates line does not list it")
        if b["fields"].get("Status") != r["verdict"]: bad.append(f"{cid}: verdict {r['verdict']} but {r['finding']} has Status {b['fields'].get('Status')}")
        if r["severity"] != b["severity"]: bad.append(f"{cid}: severity '{r['severity']}' in the table but {r['finding']} is {b['severity']}")
    bad += [f"{i}: verdict row for an id that is not a candidate" for i in sorted(set(seen) - set(cands))]
    bad += [f"citation {c}" for c in missing_citations(text, root)]
    bad += [f"secret value appears unmasked in the report: {m}" for m in security_config.unmasked_secrets(text, raw_secrets)]
    # false-alarm guard: a route that is public by design must not be reported as "has no auth"
    bad += [f"{b['fields'].get('Finding')}: reports {p} as unprotected, but it is public by design (allowlist)" for b, p in public_false_alarms(blocks, cand.get("public_ok", []))]
    return bad


def summary(text: str) -> dict:
    rows, blocks = parse_verdicts(text), parse_findings(text)
    return {"verdicts": {v: sum(r["verdict"] == v for r in rows) for v in VERDICTS},
            "findings": {s: sum(b["severity"] == s for b in blocks) for s in ("S1", "S2", "S3")},
            "confirmed": sum(b["fields"].get("Status") == "CONFIRMED" for b in blocks), "suspected": sum(b["fields"].get("Status") == "SUSPECTED" for b in blocks)}


def to_findings(text: str, label: str, sha: str, routes: int, candidates: int, probe_note: str, probe: dict | None) -> str:
    """The findings file ticket-triager reads: explorer-style header, `## Known issues re-confirmed`, one block per finding, `## Not tested`."""
    blocks, results = parse_findings(text), (probe or {}).get("results", [])
    out = [f"# Charter: security audit — authorization and configuration ({label})",
           "- Account: none for the static audit" + (f"; live probe used: {', '.join((probe or {}).get('roles_used', [])) or 'no account'}" if probe else ""),
           f"- Browser actions used: 0 (static code audit of commit {sha}: {routes} routes inventoried, {candidates} candidates reviewed by security-auditor)",
           "- Pages visited: none (API code under app/ — routers, dependencies, config, schemas)",
           f"- Live probe: {probe_note}",
           "- Stress checks: n/a (static audit)", "- Spec searches: CLAUDE.md Part 3 Pattern 2, Part 7 (ARCH-001/002/003/006/011/012/016/017/019), Part 12, Part 15.10",
           "", "## Known issues re-confirmed", "- none (qa/known-issues.md lists UI/API bugs, not security findings)", ""]
    for b in blocks:
        f, fid = dict(b["fields"]), b["fields"].get("Finding")
        mine = [r for r in results if r.get("finding") == fid]
        if mine:
            f["Evidence"] += " · Live probe: " + "; ".join(f"{r['method']} {r['path']} as {r['role']} → {r['status']} ({r['outcome']})" for r in mine)
            if f.get("Status") == "CONFIRMED" and all(r["outcome"] == "denied" for r in mine):
                f["Status"], f["Confidence"] = "SUSPECTED", "medium"
                f["Evidence"] += " — the live app DENIED every probe, which contradicts the code reading; downgraded to SUSPECTED by the runner"
        out.append(f"### [{b['kind']}] {b['severity']} — {b['title']}")
        out += [f"- {k}: {f[k]}" for k in ("Where", "Steps", "Expected", "Actual", "Evidence", "Status", "Request", "Impact", "Fix", "Spec ref", "Confidence") if f.get(k)]
        out.append("")
    nt = re.search(r"^### Not covered\s*\n(.*?)(?=^#{1,3} |\Z)", text, re.M | re.S)
    out += ["## Not tested", "- Static analysis only sees Depends chains and handler bodies; ownership checks deep inside services are judged by the agent reading code, not by execution."]
    if nt: out += [l for l in nt.group(1).strip().split("\n") if l.strip()]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("report"); c.add_argument("candidates"); c.add_argument("root")
    f = sub.add_parser("findings"); f.add_argument("report"); f.add_argument("out")
    for k in ("label", "sha", "routes", "candidates", "probe-note"): f.add_argument(f"--{k}", default="?")
    f.add_argument("--probe")
    a = ap.parse_args()
    text = open(a.report).read()
    if a.cmd == "check":
        raw = [s["raw"] for s in security_config.scan_secrets(a.root)]
        bad = check(text, json.load(open(a.candidates)), a.root, raw)
        s = summary(text)
        print("report check: verdicts " + " · ".join(f"{k} {v}" for k, v in s["verdicts"].items()) + " | findings " + " · ".join(f"{k} {v}" for k, v in s["findings"].items())
              + f" | {s['confirmed']} confirmed, {s['suspected']} suspected | {len(cited(text))} citations")
        for b in bad: print(f"  BAD {b}")
        sys.exit(1 if bad else 0)
    probe = json.load(open(a.probe)) if a.probe and os.path.exists(a.probe) else None
    open(a.out, "w").write(to_findings(text, a.label, a.sha, a.routes, a.candidates, getattr(a, "probe_note"), probe))
    print(f"FINDINGS={a.out}")
