#!/usr/bin/env python3
"""The incident-triager's word is not enough: check its report against the deterministic cluster table, then render
the findings file the ticket-triager consumes. Pure code, no model calls. Tested in test_incident_report.py.

  python3 qa/lib/incident_report.py check  <clusters.json> <report.md> --root <web_torque> [--raw <logfile> …]
  python3 qa/lib/incident_report.py render <clusters.json> [<report.md>] --out <findings.md>
  python3 qa/lib/incident_report.py scan   <file> … --raw <logfile> …        leak check of anything written from the logs

check — exit 1 (and one BAD line per problem) unless ALL hold:
  · exactly one block per cluster the runner selected, none for any other id (the agent cannot add or drop clusters)
  · every field present; Severity S1–S3 (the PII cluster is S1, fixed); Class and Diagnosis from the allowed values
  · Count equals the table's count; any other "N×" / "N occurrences" in a block is a number the table knows
  · every cited file:line exists in the checkout; a CONFIRMED diagnosis cites at least one in its root cause
  · no PII pattern, no value from the raw logs, and no redaction marker the run did not issue

render — the numbers and the evidence line come from the table, never from the agent's text.
"""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from incident_redact import Redactor, strict_leaks, unknown_markers  # noqa: E402

HEADING = "## 🚨 Incident triage"
FIELDS = ("Severity", "Class", "Diagnosis", "Count", "Root cause", "Affected", "Steps", "Expected", "Actual", "Fix direction")
CLASSES = ("code bug", "bad data", "external dependency", "expected behaviour")
CITE = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.(?:py|tsx?|jsx?|json|md|ini|toml|ya?ml|sh|sql|cfg|css|html)):(\d+)")
FOOTER = "_Automated triage by incident-triager from redacted logs. Counts and evidence lines are computed by code; diagnosis is the agent's._"


def parse_report(text):
    """→ [{'id', 'title', <field>: value …}] in report order. A field's value runs until the next '- Field:' or heading."""
    blocks = []
    text = re.sub(r"\*\*([A-Za-z ]+:)\*\*", r"\1", text).replace("**", "")   # the relaying session sometimes bolds field names
    for m in re.finditer(r"^###\s+([A-Z]\d+)\s*[—–-]\s*(.*?)\s*$\n(.*?)(?=^###\s|^##\s|^---\s*$|\Z)", text, re.M | re.S):
        b = {"id": m.group(1), "title": m.group(2).strip(), "body": m.group(3)}
        for f in re.finditer(r"^- (" + "|".join(FIELDS) + r"):[ \t]*(.*?)(?=^- (?:" + "|".join(FIELDS) + r"):|\Z)", m.group(3), re.M | re.S):
            b.setdefault(f.group(1), " ".join(f.group(2).split()))
        blocks.append(b)
    return blocks


def norm_class(v):
    v = re.sub(r"^(?:confirmed|hypothesis)\s*[—–:-]+\s*", "", v.lower().replace("behavior", "behaviour"))   # agent slip seen in eval b
    return next((c for c in CLASSES if v.startswith(c)), None)


_FILES = {}
_SKIP = {"node_modules", ".venv", "venv", "__pycache__", ".git", "runs", "dist", "evals"}


def _files(root):
    if root not in _FILES:
        _FILES[root] = [os.path.relpath(os.path.join(d, f), root) for d, ds, fs in os.walk(root)
                        if not ds.__setitem__(slice(None), [x for x in ds if x not in _SKIP]) for f in fs]
    return _FILES[root]


def resolve(root, path):
    """→ (relative path, problem). A short citation ('webhooks.py') is accepted only when exactly one file matches."""
    p = re.sub(r"^(?:\./)?(?:web_torque/)?", "", path)
    if os.path.isfile(os.path.join(root, p)):
        return p, None
    hits = [f for f in _files(root) if f == p or f.endswith("/" + p)]
    if len(hits) == 1:
        return hits[0], None
    return None, ("does not exist in the checkout" if not hits else f"is ambiguous ({len(hits)} files) — cite the full path")


def cite_problem(root, path, line):
    rel, why = resolve(root, path)
    if why:
        return why
    with open(os.path.join(root, rel), errors="replace") as fh:
        n = sum(1 for _ in fh)
    return None if 1 <= line <= n else f"does not exist in the checkout ({rel} has {n} lines)"


def allowed_numbers(c, by):
    nums = {c["count"], c.get("actors", 0), c.get("lines", c["count"])} | set((c.get("kinds") or {}).values())
    sib = [by[s]["count"] for s in c.get("siblings", [])]
    return nums | set(sib) | {c["count"] + sum(sib)}


def check(res, text, root, originals=()):
    """→ (problems, blocks). Empty problems = the report may be saved as findings."""
    bad, by = [], {c["id"]: c for c in res["clusters"]}
    if HEADING not in text:
        bad.append(f"no '{HEADING}' heading")
    blocks = parse_report(text)
    ids = [b["id"] for b in blocks]
    for cid in res["selected"]:
        if ids.count(cid) != 1:
            bad.append(f"{cid}: {'no block' if cid not in ids else 'more than one block'} — every selected cluster gets exactly one")
    for b in blocks:
        cid = b["id"]
        if cid not in by:
            bad.append(f"{cid}: not a cluster in the table (invented id)"); continue
        if cid not in res["selected"]:
            bad.append(f"{cid}: not selected for diagnosis (known, noise, sibling or below the top N)"); continue
        c = by[cid]
        for f in FIELDS:
            if not b.get(f):
                bad.append(f"{cid}: field '{f}' missing or empty")
        if not b["title"] or len(b["title"]) > 90:
            bad.append(f"{cid}: title missing or longer than 90 chars")
        sev = (b.get("Severity") or "")[:2]
        if sev not in ("S1", "S2", "S3"):
            bad.append(f"{cid}: Severity must be S1, S2 or S3")
        elif c["kind"] == "pii" and sev != "S1":
            bad.append(f"{cid}: PII in logs is S1 (ARCH-012/019) — not the agent's call")
        if b.get("Class") and not norm_class(b["Class"]):
            bad.append(f"{cid}: Class must start with one of: {', '.join(CLASSES)}")
        diag = (b.get("Diagnosis") or "").split()[:1]
        if diag and diag[0].strip(".:—-") not in ("CONFIRMED", "HYPOTHESIS"):
            bad.append(f"{cid}: Diagnosis must start with CONFIRMED or HYPOTHESIS")
        cnt = re.match(r"\d+", b.get("Count") or "")
        if cnt and int(cnt.group(0)) != c["count"]:
            bad.append(f"{cid}: Count {cnt.group(0)} does not match the table ({c['count']})")
        elif b.get("Count") and not cnt:
            bad.append(f"{cid}: Count is not a number")
        ok = allowed_numbers(c, by)
        for n in re.findall(r"(\d+)\s*(?:×|occurrences?\b)", b["body"]):
            if int(n) not in ok:
                bad.append(f"{cid}: '{n}×' is not a number from the cluster table")
        if diag and diag[0].startswith("CONFIRMED") and not CITE.search(b.get("Root cause") or ""):
            bad.append(f"{cid}: CONFIRMED needs a file:line in Root cause (otherwise it is a HYPOTHESIS)")
    for path, line in sorted(set(CITE.findall(text))):
        why = cite_problem(root, path, int(line))
        if why:
            bad.append(f"citation {path}:{line} {why}")
    leaks = strict_leaks(text)
    if leaks:
        bad.append(f"PII pattern in the report: {', '.join(leaks)}")
    unknown = unknown_markers(text, res.get("markers", []))
    if unknown:
        bad.append(f"redaction marker(s) this run never issued: {', '.join(unknown)}")
    n = sum(1 for o in originals if o in text)
    if n:
        bad.append(f"{n} raw value(s) from the unredacted log appear in the report (un-redacted)")
    return bad, blocks


# ---------------------------------------------------------------- findings file (app-explorer format + 4 extra bullets)
def evidence(c, by):
    if c["kind"] == "pii":
        kinds = ", ".join(f"{k} {v}" for k, v in sorted(c["kinds"].items()))
        where = ", ".join(f"{l['where']} ({l['kind']})" for l in c["locations"][:12]) + (" …" if len(c["locations"]) > 12 or c["more_locations"] else "")
        return f"{c['count']} value(s) in {c['lines']} raw log line(s) — {kinds}. Locations (source:line, values withheld): {where}. incident-fp: {c['fp']}"
    seen = f"first seen {c['first_seen']}, last seen {c['last_seen']}" if c["first_seen"] else f"log lines {c['first_line']} … {c['last_line']} (no timestamps)"
    ev = f"{c['count']}× {c['title']}; {seen}; distinct clients/users: {c['actors'] or 'not derivable'}."
    if c["kind"] == "exception":
        ev += f" Log excerpt (data): `{c['exc_type']}: {(c['message'] or '')[:120]}`."
    for s in c.get("siblings", []):
        ev += f" Same family: {s} {by[s]['count']}× {by[s]['title']}."
    return ev + f" incident-fp: {c['fp']}"


def render(res, blocks=None):
    by = {c["id"]: c for c in res["clusters"]}
    t, label = res["totals"], res.get("label", "logs")
    L = [f"# Charter: production log triage — {label}",
         "- Account: none (log analysis by qa/triage_logs.sh, no browser)",
         f"- Browser actions used: none — {t['lines']} log lines, {t['requests']} requests, {t['error_events']} error events",
         "- Pages visited: none — sources: " + ", ".join(f"{m['alias']} ({m['kept']} lines)" for m in res["sources"])
         + (f", window {res['window'][0]} → {res['window'][1]}" if res["window"] else ", no timestamps in the logs"),
         "- Stress checks: not applicable (log analysis)", "- Spec searches: not applicable (log analysis)", "",
         "## Known issues re-confirmed"]
    known = [c for c in res["clusters"] if "known" in c]
    L += [f"- {c['known']['ref']} — {c['title']}, {c['count']}× in this log (matched by {c['known']['how']})" for c in known] or ["- none"]
    L.append("")
    expected = []
    for b in blocks or []:
        c = by.get(b["id"])
        if not c or not c.get("selected"):
            continue
        if norm_class(b.get("Class", "")) == "expected behaviour" and c["kind"] != "pii":
            expected.append(f"{c['id']} ({c['count']}×) {c['title']} — {b.get('Root cause', '')}"); continue
        sev = "S1" if c["kind"] == "pii" else b["Severity"][:2]
        cite = CITE.search(b.get("Root cause", ""))
        where = (f"{c['route']} → {c['status']}" if c.get("route") else "raw application logs" if c["kind"] == "pii" else "background job / no request line")
        where += (f" · `{cite.group(1)}:{cite.group(2)}`" if cite else "") + f" (cluster {c['id']})"
        L += [f"### [BUG] {sev} — {b['title'][:70]}",
              f"- Where: {where}", f"- Steps: {b['Steps']}", f"- Expected: {b['Expected']}", f"- Actual: {b['Actual']}",
              f"- Evidence: {evidence(c, by)}",
              "- Spec ref: " + ("CLAUDE.md ARCH-012 (Aadhaar never logged), ARCH-019 (phone never logged)" if c["kind"] == "pii" else "none"),
              f"- Confidence: {'high' if c['tier'] >= 3 or c['count'] >= 2 else 'medium'}",
              f"- Diagnosis: {b['Diagnosis']} · Root cause: {b['Root cause']}", f"- Class: {b['Class']}",
              f"- Affected: {b['Affected']}", f"- Fix direction: {b['Fix direction']}", ""]
    L.append("## Not tested")
    deferred = [c for c in res["clusters"] if c.get("deferred")]
    L += [f"- Not diagnosed (below the top {res['top_n']}): {c['id']} {c['count']}× {c['title']} · incident-fp: {c['fp']}" for c in deferred]
    L += [f"- Judged expected behaviour, not reported as a bug: {e}" for e in expected]
    noise = [c for c in res["clusters"] if "noise" in c]
    if noise:
        L.append("- Filtered as noise (qa/incident-triager/config.json): " + "; ".join(f"{c['count']}× {c['title']} [{c['noise']['id']}]" for c in noise))
    L.append(f"- {t['unparsed']} log line(s) in a format the parser does not know were skipped." if t["unparsed"] else "- All log lines were parsed.")
    L.append("- Log analysis only: nothing was reproduced against a running app.")
    for m in res["sources"]:
        if m.get("note"): L.append(f"- {m['alias']}: {m['note']}")
    L += ["", "---", FOOTER]
    return "\n".join(L) + "\n"


def main():
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ("check", "render", "scan"):
        sys.exit(__doc__)
    def opt(k):
        if k in a:
            i = a.index(k); v = a[i + 1]; del a[i:i + 2]; return v
    raw = []
    if "--raw" in a:
        i = a.index("--raw"); raw = a[i + 1:]; del a[i:]
    root, out = opt("--root"), opt("--out")
    if a[0] == "scan":
        red = Redactor()
        for p in raw:
            for line in open(p, errors="replace"):
                red.redact(line)
        bad = 0
        for f in a[1:]:
            text = open(f, errors="replace").read()
            leaks, n = strict_leaks(text), sum(1 for o in red.originals if o in text)
            if leaks or n:
                bad += 1; print(f"  LEAK {os.path.basename(f)}: patterns {leaks or 'none'} · {n} raw value(s) from the log")
        print(f"leak scan: {len(a) - 1} file(s) · {len(red.originals)} raw value(s) screened · {bad} leaking")
        sys.exit(1 if bad else 0)
    res = json.load(open(a[1]))
    text = open(a[2]).read() if len(a) > 2 else ""
    if a[0] == "render":
        open(out, "w").write(render(res, parse_report(text) if text else None)); return
    red = Redactor()
    for p in raw:
        for line in open(p, errors="replace"):
            red.redact(line)
    bad, blocks = check(res, text, root, red.originals)
    print(f"report check: {len(res['selected'])} cluster(s) selected · {len(blocks)} block(s) · "
          f"{len(set(CITE.findall(text)))} citation(s) · {len(red.originals)} raw value(s) screened · {len(bad)} problem(s)")
    for b in bad: print(f"  BAD {b}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
