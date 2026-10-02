#!/usr/bin/env python3
"""Check the contract-checker agent's findings against the code, and assemble the final report — pure code.

  python3 qa/lib/contract_report.py check    <table.json> <findings.md> <web_torque root>   → exit 1 + one BAD line per problem
  python3 qa/lib/contract_report.py assemble <table.json> <findings.md|-> <label> <out.md>  → prints VERDICT= BLOCKING= SHOULD_FIX= NOTES=

The agent's word is not enough (`check` — tested in test_contract_checker.py):
  · every work item (W1…, M1…) has exactly one row with a valid result; no rows for items that were not given
  · a W row marked MISMATCH has a BLOCKING or SHOULD-FIX finding; a W row marked MATCH has no BLOCKING finding
  · every BLOCKING / SHOULD-FIX finding names its item and cites `file:line` on BOTH sides (frontend/… and app/…)
  · every cited file exists and has that line
  · any claim that a route is missing or has the wrong method must be in the code's own table — the agent may not
    invent a route mismatch that the table contradicts
The VERDICT is computed here, not by the agent: route mismatches proven by code (new ones only, when checking a change)
and the agent's checked BLOCKING findings make it CONTRACT BROKEN.
"""
import json, os, re, sys

HEADING = "## 🔌 Contract findings"
RESULTS = {"W": ("MATCH", "MISMATCH", "UNSURE"), "M": ("FRONTEND-FIX", "BACKEND-FIX", "UNSURE")}
SEVERITIES = ("BLOCKING", "SHOULD-FIX", "NOTE")
BROKEN = ("no-route", "method-mismatch", "param-type")
CITE = re.compile(r"(?<![\w/.-])((?:web_torque/)?(?:frontend|app)/[\w./\[\]-]+\.(?:tsx?|py|jsx?)):(\d+)(?:-(\d+))?")
CLAIM = re.compile(r"no (?:such |matching |backend )?route|route (?:does not|doesn't) exist|(?:does not|doesn't) exist|not registered|not mounted|"
                   r"missing route|no endpoint|\b404\b|\b405\b|wrong (?:http )?method|method mismatch|not found on the backend", re.I)
ENDPOINT = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+`?(/[\w/{}$.:\-]*)")


def findings(text):
    """→ {severity: [bullet text]} from the '### Findings' part. 'None' bullets are dropped."""
    out = {s: [] for s in SEVERITIES}
    for sev in SEVERITIES:
        m = re.search(r"\*\*" + sev + r"\*\*[^\n]*\n(.*?)(?=\n\*\*(?:BLOCKING|SHOULD-FIX|NOTE)\*\*|\n###|\n---|\Z)", text, re.S)
        if not m:
            continue
        for b in re.split(r"\n(?=- )", m.group(1).strip()):
            b = b.strip()
            if b.startswith("- ") and b[2:].strip().rstrip(".").lower() not in ("none", "…", "..."):
                out[sev].append(b[2:].strip())
    return out


def rows(text):
    """→ [(id, result)] of the answer table (a row is `| W1 | … | RESULT | detail |`)."""
    return re.findall(r"^\|\s*([WM]\d+)\s*\|[^\n]*?\|\s*([A-Z][A-Z-]+)\s*\|[^\n]*\|\s*$", text, re.M)


def norm_endpoint(path, base="/api/v1"):
    path = re.sub(r"\$\{[^}]*\}|\{[^}]*\}|:\w+", "{}", path.rstrip(".,;:)`"))
    path = "/" + "/".join(s for s in path.split("/") if s)
    return path if path.startswith(base + "/") or path == base else base + path


def generic(path):
    return "/" + "/".join("{}" if s.startswith("{") else s for s in path.split("/") if s)


def claimed_missing(line):
    """Endpoints a line claims to be missing / wrong-method: `NO-ROUTE: METHOD /path` tags, and — in prose — the
    endpoint named closest BEFORE the claim words (so 'GET /a has no route; closest is GET /b' claims only /a)."""
    out = [(m, p) for m, p in re.findall(r"NO-ROUTE:\s*`?(GET|POST|PUT|PATCH|DELETE)\s+(/[\w/{}$.:\-]*)", line)]
    for c in CLAIM.finditer(line):
        before = [e for e in ENDPOINT.finditer(line) if e.end() <= c.start()]
        after = [e for e in ENDPOINT.finditer(line) if e.start() >= c.end()]
        e = before[-1] if before else (after[0] if after else None)
        if e: out.append((e.group(1), e.group(2)))
    return {(m, generic(norm_endpoint(p))) for m, p in out}


def check(tab, text, root):
    bad = []
    if HEADING not in text:
        return [f"report has no '{HEADING}' heading"]
    items = {it["id"]: it for it in tab["worklist"]}
    got = rows(text)
    seen = [i for i, _ in got]
    res = dict(got)
    for i, it in items.items():
        if i not in res: bad.append(f"{i}: no table row with a result")
        elif res[i] not in RESULTS[it["kind"]]: bad.append(f"{i}: result '{res[i]}' is not one of {'/'.join(RESULTS[it['kind']])}")
        if seen.count(i) > 1: bad.append(f"{i}: answered more than once")
    bad += [f"{i}: not a work item" for i in sorted(set(seen) - set(items))]
    f = findings(text)
    cited_by = {s: set() for s in SEVERITIES}
    for sev in SEVERITIES:
        for b in f[sev]:
            ids = set(re.findall(r"\b([WM]\d+)\b", b.split("—")[0] if "—" in b else b[:80]))
            cited_by[sev] |= ids
            if sev == "NOTE":
                continue
            short = b[:70].replace("\n", " ")
            if not ids & set(items): bad.append(f"{sev} finding names no work item: {short}…")
            sides = {c[0].replace("web_torque/", "").split("/")[0] for c in CITE.findall(b)}
            if sides != {"frontend", "app"}:
                bad.append(f"{sev} finding must cite file:line on BOTH sides (frontend/… and app/…): {short}…")
    for i, it in items.items():
        if it["kind"] != "W": continue
        if res.get(i) == "MISMATCH" and i not in cited_by["BLOCKING"] | cited_by["SHOULD-FIX"]:
            bad.append(f"{i}: marked MISMATCH but no BLOCKING / SHOULD-FIX finding explains it")
        if res.get(i) == "MATCH" and i in cited_by["BLOCKING"]:
            bad.append(f"{i}: marked MATCH but a BLOCKING finding names it")
    # citations
    for path, a, b in sorted(set(CITE.findall(text))):
        p = os.path.join(root, path.replace("web_torque/", "", 1))
        if not os.path.isfile(p):
            bad.append(f"citation {path}:{a} — file not found"); continue
        n = sum(1 for _ in open(p, errors="ignore"))
        if int(b or a) > n or int(a) < 1: bad.append(f"citation {path}:{b or a} — file has {n} lines")
    # route claims must be in the code's table
    proven = {(c["method"], generic(c["path"])) for c in tab["calls"] if c["status"] in BROKEN or c["status"] == "allowed"}
    for line in text.split("\n"):
        for m, p in sorted(claimed_missing(line)):
            if (m, p) not in proven:
                bad.append(f"claims {m} {p} is missing / wrong method, but the route table does not say so")
    return bad


def assemble(tab, text, label):
    """→ (report markdown, verdict, counts). `text` is the CHECKED agent findings, or None when no agent ran."""
    from contract_match import table_md
    mode, counts = tab["mode"], tab["counts"]
    f = findings(text) if text else {s: [] for s in SEVERITIES}
    scope = [c for c in tab["calls"] if c["status"] in BROKEN and (mode == "full" or c.get("new"))]
    blocking, should = len(scope) + len(f["BLOCKING"]), len(f["SHOULD-FIX"])
    verdict = "CONTRACT BROKEN" if blocking else "WARNINGS" if should else "CONTRACT OK"
    why = []
    if scope: why.append(f"{len(scope)} frontend call(s) {'newly ' if mode == 'diff' else ''}hit no matching backend route")
    if f["BLOCKING"]: why.append(f"{len(f['BLOCKING'])} response-shape mismatch(es) will break at runtime")
    if not why: why.append(f"{should} thing(s) to fix, none breaks at runtime" if should else
                           ("the change breaks no route and no compared response shape" if mode == "diff" else "every call has a route and every compared shape agrees"))
    out = [f"## 🔌 Contract check — {label}", "", f"**Verdict: {verdict}** — {'; '.join(why)}", "",
           f"BLOCKING: {blocking} · SHOULD-FIX: {should} · NOTE: {len(f['NOTE'])}", "",
           "### Routes — computed from the code (no model)", table_md(tab, mode, counts), ""]
    if mode == "diff":
        old = counts["mismatches"] - counts["new"]
        if old: out += [f"_{old} route mismatch(es) were already on the base branch — not caused by this change, not counted, not listed (run `qa/check_contracts.sh` for the full table)._", ""]
    n_w = sum(it["kind"] == "W" for it in tab["worklist"])
    if text:
        body = text[text.find(HEADING) + len(HEADING):].strip()
        body = re.sub(r"\n---\n_[^\n]*_\s*$", "", body).strip()
        out += [f"### Response shapes — compared by the agent ({n_w} endpoint(s){', a bounded sample' if mode == 'full' else ' touched by the change'})", body, ""]
    elif tab["worklist"]:
        out += ["### Response shapes", f"_Not compared: the agent did not run (NO_AGENT=1). {n_w} endpoint(s) were queued._", ""]
    else:
        out += ["### Response shapes", "_Nothing to compare: the change touches no endpoint, service function, response model or mapper._", ""]
    out += ["---", "_Automated check by contract-checker: routes are matched by code, response shapes by an agent whose every claim was machine-checked. Advisory — a human decides._"]
    return "\n".join(out) + "\n", verdict, {"blocking": blocking, "should_fix": should, "notes": len(f["NOTE"])}


def main():
    cmd, a = sys.argv[1], sys.argv[2:]
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    tab = json.load(open(a[0]))
    if cmd == "check":
        bad = check(tab, open(a[1]).read(), a[2])
        print(f"findings check: {len(tab['worklist'])} item(s) · {len(bad)} problem(s)")
        for b in bad: print(f"  BAD {b}")
        sys.exit(1 if bad else 0)
    text = None if a[1] == "-" else open(a[1]).read()
    md, verdict, n = assemble(tab, text, a[2])
    open(a[3], "w").write(md)
    print(f"VERDICT={verdict}\nBLOCKING={n['blocking']}\nSHOULD_FIX={n['should_fix']}\nNOTES={n['notes']}")


if __name__ == "__main__":
    main()
