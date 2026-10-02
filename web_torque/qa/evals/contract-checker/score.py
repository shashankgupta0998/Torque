#!/usr/bin/env python3
"""Score the contract-checker eval from the latest run of each case — see answer-key.md."""
import glob, json, os, re, sys

QA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(QA, "lib"))
from contract_report import findings, rows

UNREAD = "/api/v1/notifications/unread-count"

def latest(case):
    runs = sorted(glob.glob(os.path.join(QA, "runs", f"contracts-{case}-*")))
    return runs[-1] if runs else None

def load(run):
    rd = lambda f: open(os.path.join(run, f)).read() if os.path.exists(os.path.join(run, f)) else ""
    tab = json.load(open(os.path.join(run, "table.json"))) if os.path.exists(os.path.join(run, "table.json")) else None
    verdict = dict(l.split("=", 1) for l in rd("verdict.txt").splitlines() if "=" in l)
    cost = sum(json.load(open(f)).get("total_cost_usd", 0) for f in glob.glob(os.path.join(run, "checker*.json")))
    return tab, verdict, rd("findings.md"), rd("run.log"), cost

def broken(tab, new_only=False):
    return {(c["method"], c["path"], c["status"]) for c in tab["calls"]
            if c["status"] in ("no-route", "method-mismatch", "param-type") and (c.get("new") or not new_only)}

def item_for(tab, path):
    return [it["id"] for it in tab["worklist"] if it["kind"] == "W" and it["call"]["path"] == path]

def check(case):
    run = latest(case)
    if not run: return ["no run found"], 0
    tab, v, text, log, cost = load(run)
    bad = []
    if "FAILED:" in log: bad.append("runner failed: " + re.search(r"FAILED: (.*)", log).group(1)[:120])
    if not tab or not v: return bad + ["no table / verdict"], cost
    blocking, verdict = int(v.get("BLOCKING", -1)), v.get("VERDICT")
    f = findings(text) if text else {"BLOCKING": [], "SHOULD-FIX": [], "NOTE": []}
    if case == "full":      # K — the known issue still in the code must be found by code alone
        hit = [c for c in tab["calls"] if (c["method"], c["path"], c["status"]) == ("GET", "/api/v1/reviews/me", "no-route")]
        if not hit or hit[0]["file"] != "frontend/src/services/reviews.ts": bad.append("KI-2 (GET /reviews/me → 404, services/reviews.ts) not in the table")
        if verdict != "CONTRACT BROKEN": bad.append(f"verdict {verdict}")
    elif case == "eval-P":  # planted wrong prefix + KI-1 equivalent → both NEW, by code
        want = {("GET", "/api/v1/provider-portal/drivers", "no-route"), ("GET", "/api/v1/bookings", "method-mismatch")}
        got = broken(tab, new_only=True)
        if got != want: bad.append(f"new mismatches {sorted(got)} != planted {sorted(want)}")
        if verdict != "CONTRACT BROKEN" or blocking < 2: bad.append(f"verdict {verdict}, blocking {blocking}")
    elif case == "eval-F":  # planted renamed backend field → the agent must flag it BLOCKING with both sides cited
        ids = item_for(tab, UNREAD)
        if not ids: bad.append("the touched endpoint is not on the work list")
        if broken(tab, new_only=True): bad.append(f"false NEW route mismatch: {sorted(broken(tab, True))}")
        hit = [b for b in f["BLOCKING"] if any(re.search(rf"\b{i}\b", b) for i in ids)]
        if not hit: bad.append(f"no BLOCKING finding for {ids} (unread-count) — {dict(rows(text))}")
        elif not (re.search(r"app/(schemas/notification|routers/notifications)\.py:\d+", hit[0]) and re.search(r"frontend/src/[\w./-]+:\d+", hit[0])):
            bad.append("the BLOCKING finding does not cite both sides")
        elif "count" not in hit[0]: bad.append("the BLOCKING finding does not name the field")
        if verdict != "CONTRACT BROKEN": bad.append(f"verdict {verdict}")
    elif case == "eval-B":  # benign backend change on the same endpoint → the agent runs and must NOT block
        ids = item_for(tab, UNREAD)
        if not ids: bad.append("the touched endpoint is not on the work list")
        if not text: bad.append("the agent did not run")
        if blocking != 0 or f["BLOCKING"]: bad.append(f"false alarm: {blocking} BLOCKING — {f['BLOCKING'][:1]}")
        if any(dict(rows(text)).get(i) == "MISMATCH" for i in ids): bad.append("unread-count marked MISMATCH for a compatible change")
    elif case == "eval-N":  # clean, frontend-only change that touches no API → nothing to do, no alarm, $0
        if tab["worklist"]: bad.append(f"{len(tab['worklist'])} work item(s) for a change that touches no endpoint")
        if verdict != "CONTRACT OK" or blocking != 0: bad.append(f"verdict {verdict}, blocking {blocking}")
        if cost: bad.append(f"spent ${cost:.2f} on a change with nothing to compare")
    return bad, cost

CASES = [("full", "K  known issue KI-2 (code only)"), ("eval-P", "P  planted prefix + KI-1 (code only)"),
         ("eval-F", "F  planted renamed field (agent)"), ("eval-B", "B  benign backend change (agent)"), ("eval-N", "N  clean frontend-only change")]
score = total = 0
for case, name in CASES:
    bad, cost = check(case); score += not bad; total += cost
    print(f"{name:40s} {'PASS' if not bad else 'FAIL — ' + '; '.join(bad)}   (${cost:.2f})")
print(f"\nscore {score}/{len(CASES)} · agent cost ${total:.2f}")
sys.exit(0 if score == len(CASES) else 1)
