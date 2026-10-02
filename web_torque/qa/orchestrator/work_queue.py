#!/usr/bin/env python3
"""Work queue for the orchestrator — pure code, no model calls.
Decides, for every open issue, whether an agent may work on it NOW, and why / why not.

  python3 qa/orchestrator/work_queue.py            → table (human)
  python3 qa/orchestrator/work_queue.py --json     → machine-readable, ready items first

Eligibility (all must hold):  open · labelled AFK · not HITL · nothing under "## Blocked by" still open ·
no open PR already fixing it · fewer than MAX_ATTEMPTS failed agent attempts (qa/orchestrator/state.json)
Order: severity S1 > S2 > S3 > unlabelled, then oldest first.
"""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
MAX_ATTEMPTS = json.load(open(os.path.join(HERE, "config.json")))["max_attempts"]   # shared with guards.py

def gh(*args):
    return json.loads(subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout)

def severity(title):
    m = re.match(r"\[S(\d)\]", title or "")
    return int(m.group(1)) if m else 9

def blocked_refs(body):
    m = re.search(r"##\s*Blocked by(.*?)(\n## |\Z)", body or "", re.S)
    return sorted(set(int(n) for n in re.findall(r"#(\d+)", m.group(1)))) if m else []

def classify(issues, prs, state):
    """Pure decision logic — no I/O. Returns one row per issue with status + reason."""
    open_numbers = {i["number"] for i in issues} | {p["number"] for p in prs}
    pr_for = {}
    for p in prs:
        refs = {int(n) for n in re.findall(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", p.get("body") or "", re.I)}
        m = re.match(r"fix/(\d+)-", p["headRefName"]);  refs |= {int(m.group(1))} if m else set()
        for n in refs: pr_for.setdefault(n, p["number"])
    rows = []
    for i in issues:
        n, labels = i["number"], {l["name"] for l in i["labels"]}
        att = state.get("issues", {}).get(str(n), {}).get("failed_attempts", 0)
        still_blocking = [b for b in blocked_refs(i.get("body")) if b in open_numbers]
        if "AFK" not in labels:        status, why = "skip", "HITL — needs a human decision" if "HITL" in labels else "not labelled AFK"
        elif "HITL" in labels:         status, why = "skip", "labelled both AFK and HITL — treat as HITL"
        elif n in pr_for:              status, why = "in-review", f"PR #{pr_for[n]} already open"
        elif still_blocking:           status, why = "blocked", "blocked by " + ", ".join(f"#{b}" for b in still_blocking)
        elif att >= MAX_ATTEMPTS:      status, why = "needs-human", f"{att} failed agent attempts"
        else:                          status, why = "ready", f"S{severity(i['title'])} · {att} previous attempt(s)"
        rows.append({"issue": n, "title": i["title"], "status": status, "why": why,
                     "severity": severity(i["title"]), "created": i["createdAt"]})
    order = {"ready": 0, "in-review": 1, "blocked": 2, "needs-human": 3, "skip": 4}
    rows.sort(key=lambda r: (order[r["status"]], r["severity"], r["created"]))
    return rows

def fetch():
    """(issues, prs) from GitHub — the only I/O in this module."""
    issues = gh("issue", "list", "--state", "open", "--limit", "200", "--json", "number,title,labels,body,createdAt")
    prs = gh("pr", "list", "--state", "open", "--limit", "200", "--json", "number,headRefName,body,isDraft")
    return issues, prs

def main():
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"issues": {}}
    rows = classify(*fetch(), state)
    if "--json" in sys.argv:
        print(json.dumps(rows, indent=1)); return
    print(f"{'issue':<7}{'status':<12}{'why':<44}title")
    for r in rows:
        print(f"#{r['issue']:<6}{r['status']:<12}{r['why'][:43]:<44}{r['title'][:60]}")
    print(f"\nREADY: {sum(r['status']=='ready' for r in rows)} of {len(rows)} open issues")

if __name__ == "__main__":
    main()
