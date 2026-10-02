#!/usr/bin/env python3
"""The permanent browser regression suite: manifest, candidate discovery, flake decision, quarantine.
Pure code, no model calls — tested in test_regression_suite.py. CLI used by qa/curate_regression.sh and
qa/run_regression.sh (run with no arguments for the command list).

Suite layout (default qa/browser/regression/, override with SUITE=<dir>):
  manifest.json        { version, specs: [entry], rejected: [log of candidates that did not enter] }
  specs/<id>.cjs       one harness spec per entry

Rules (each has a test):
  · candidate   = latest complete verify run of a PR that is MERGED, proof VERIFIED and report VERIFIED,
                  whose spec (by sha256) was not curated before (promoted, merged or rejected)
  · flake       = N harness runs: all pass → stable · some pass, some not → flaky · no pass → failing (or broken
                  if every run was BROKEN). Promotion needs GATE_RUNS/GATE_RUNS passes.
  · quarantine  = a suite spec that turns out flaky is set to status "quarantined" (reason + run recorded) and is
                  skipped by run_regression — the entry and the file stay; only a human un-quarantines.
  · weakened    = a spec that passes but no longer makes an assertion recorded at promotion is a FAILURE.
"""
import glob, json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regression_spec as rs

GATE_RUNS = 3
HISTORY = 20
REQUIRED = ("id", "file", "status", "proves", "routes", "account", "sources", "assertions", "added", "last_result", "history", "flakes")


# ---------- manifest ----------
def empty():
    return {"version": 1, "specs": [], "rejected": []}


def load(suite):
    p = os.path.join(suite, "manifest.json")
    if not os.path.exists(p):
        return empty()
    m = json.load(open(p))
    m.setdefault("specs", []); m.setdefault("rejected", [])
    return m


def save(suite, m):
    os.makedirs(os.path.join(suite, "specs"), exist_ok=True)
    m["specs"].sort(key=lambda e: e["id"])
    with open(os.path.join(suite, "manifest.json"), "w") as f:
        json.dump(m, f, indent=1, ensure_ascii=False); f.write("\n")


def entry(m, sid):
    return next((e for e in m["specs"] if e["id"] == sid), None)


def active(m):
    return [e for e in m["specs"] if e.get("status") == "active"]


def validate(m, suite):
    """Manifest ↔ files on disk. Empty list = consistent and every entry complete."""
    bad, seen = [], set()
    for e in m["specs"]:
        sid = e.get("id", "?")
        bad += [f"{sid}: missing field '{k}'" for k in REQUIRED if k not in e]
        if not re.fullmatch(rs.ID_RE, str(sid)): bad.append(f"{sid}: bad id")
        if sid in seen: bad.append(f"{sid}: duplicate id")
        seen.add(sid)
        if e.get("file") != f"specs/{sid}.cjs": bad.append(f"{sid}: file must be specs/{sid}.cjs")
        elif not os.path.exists(os.path.join(suite, e["file"])): bad.append(f"{sid}: {e['file']} does not exist")
        if e.get("status") not in ("active", "quarantined"): bad.append(f"{sid}: status must be active|quarantined")
        if e.get("status") == "quarantined" and not (e.get("quarantine") or {}).get("reason"): bad.append(f"{sid}: quarantined without a reason")
        if not str(e.get("proves", "")).strip(): bad.append(f"{sid}: 'proves' is empty")
        if not e.get("routes"): bad.append(f"{sid}: no routes")
        if e.get("account") not in rs.ACCOUNTS: bad.append(f"{sid}: account '{e.get('account')}' unknown")
        if not e.get("assertions"): bad.append(f"{sid}: no assertions recorded")
        srcs = e.get("sources") or []
        if not srcs or any(not s.get("spec_sha256") or ("issue" not in s and "pr" not in s) for s in srcs):
            bad.append(f"{sid}: every source needs spec_sha256 and an issue or PR")
    on_disk = {os.path.basename(p)[:-4] for p in glob.glob(os.path.join(suite, "specs", "*.cjs"))}
    bad += [f"specs/{x}.cjs has no manifest entry (orphan)" for x in sorted(on_disk - seen)]
    return bad


def known_shas(m):
    """sha256 of every candidate already curated (promoted, merged or rejected) → never curated twice."""
    out = {}
    for e in m["specs"]:
        for s in e.get("sources") or []:
            out[s["spec_sha256"]] = f"in suite as {e['id']}"
    for r in m["rejected"]:
        out.setdefault(r["spec_sha256"], f"{r['decision']} on {r['at'][:10]}: {r['reason']}")
    return out


def dedupe_entries(m, suite):
    """The suite as duplicate_signals() wants it."""
    out = []
    for e in m["specs"]:
        p = os.path.join(suite, e["file"])
        out.append({"id": e["id"], "issues": [s["issue"] for s in e["sources"] if s.get("issue") is not None],
                    "shas": [s["spec_sha256"] for s in e["sources"]], "src": open(p).read() if os.path.exists(p) else ""})
    return out


def new_id(issue, hint, taken=()):
    """Deterministic id for a promoted spec: issue-<n>-<slug of the hint>."""
    hint = os.path.basename(hint)[:-4] if hint.endswith(".cjs") else hint       # a spec file name, or an issue title
    slug = re.sub(r"[^a-z0-9]+", "-", re.sub(r"^issue-\d+-?", "", hint.lower())).strip("-")
    slug = "-".join(slug.split("-")[:5])[:40].strip("-") or "spec"
    base = f"issue-{issue}-{slug}" if issue is not None else f"spec-{slug}"
    sid, n = base, 2
    while sid in taken:
        sid, n = f"{base}-{n}", n + 1
    return sid


def make_entry(sid, proves, src, source, assertions, today, gate_runs, run):
    return {"id": sid, "file": f"specs/{sid}.cjs", "status": "active", "proves": proves, "routes": rs.routes(src),
            "account": rs.account(src), "sources": [source], "assertions": sorted(set(assertions)), "added": today,
            "last_result": {"at": today, "result": "pass", "runs": gate_runs, "run": run},
            "history": [{"at": today, "result": "pass"}], "flakes": 0, "quarantine": None}


def merge_into(e, proves, src, source, assertions, today, gate_runs, run):
    e["sources"].append(source); e["routes"] = rs.routes(src); e["account"] = rs.account(src)
    e["assertions"] = sorted(set(e["assertions"]) | set(assertions)); e["proves"] = proves or e["proves"]
    e["last_result"] = {"at": today, "result": "pass", "runs": gate_runs, "run": run}
    e["history"] = (e["history"] + [{"at": today, "result": "pass"}])[-HISTORY:]


def reject(m, source, decision, reason, at):
    m["rejected"].append({**source, "decision": decision, "reason": reason[:300], "at": at})


# ---------- flake decision + quarantine ----------
def classify(statuses):
    """Harness run statuses ('pass' | 'fail' | 'broken') → stable | flaky | failing | broken."""
    s = list(statuses)
    if s and all(x == "pass" for x in s): return "stable"
    if any(x == "pass" for x in s): return "flaky"
    return "broken" if not s or all(x == "broken" for x in s) else "failing"


def gate(statuses, need=GATE_RUNS):
    """Promotion gate: at least `need` runs and every one a pass. → (ok, 'p/n classification')"""
    s = list(statuses)
    return len(s) >= need and classify(s) == "stable", f"{s.count('pass')}/{len(s)} {classify(s)}"


def needs_rerun(statuses):
    """run_regression runs each spec once; anything but a pass is re-run until GATE_RUNS results exist, so one
    red run can be told apart: real failure (never passes) vs flake (passes sometimes)."""
    return 0 if list(statuses) == ["pass"] else max(0, GATE_RUNS - len(statuses))


def record(m, sid, statuses, seen_assertions, at, run):
    """Write one suite-run result into the entry. → outcome: pass | fail | broken | flaky (→ quarantined) | weakened."""
    e = entry(m, sid)
    kind = classify(statuses)
    outcome = {"stable": "pass", "flaky": "flaky", "failing": "fail", "broken": "broken"}[kind]
    missing = sorted(set(e["assertions"]) - set(seen_assertions)) if outcome == "pass" else []
    if missing:
        outcome = "weakened"
    e["last_result"] = {"at": at, "result": outcome, "runs": list(statuses), "run": run}
    if missing: e["last_result"]["missing_assertions"] = missing
    e["history"] = (e.get("history", []) + [{"at": at, "result": outcome}])[-HISTORY:]
    if outcome == "flaky":
        e["flakes"] = e.get("flakes", 0) + 1
        quarantine(m, sid, f"flaky in suite run: {' '.join(statuses)}", at, run)
    return outcome


def quarantine(m, sid, reason, at, run=""):
    e = entry(m, sid)
    e["status"] = "quarantined"; e["quarantine"] = {"at": at, "reason": reason, "run": run}


def unquarantine(m, sid):
    e = entry(m, sid)
    e["status"] = "active"; e["quarantine"] = None


def suite_exit(outcomes):
    """Exit code of a suite run: 1 a real failure (fail / broken / weakened) · 3 no failure but a spec was
    quarantined as flaky in this run · 0 all pass."""
    v = set(outcomes.values())
    return 1 if v & {"fail", "broken", "weakened"} else 3 if "flaky" in v else 0


# ---------- candidate discovery ----------
def _report_verdict(run):
    p = os.path.join(run, "report.md")
    m = re.search(r"Verdict:\s*(VERIFIED|NOT FIXED|REGRESSION|COULD NOT REPRODUCE|NEEDS HUMAN)", open(p).read()) if os.path.exists(p) else None
    return m.group(1) if m else None


def _issue_of(run):
    try:
        d = json.load(open(os.path.join(run, "pr.json")))
        m = re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", d.get("body") or "", re.I) or re.match(r"fix/(\d+)-", d.get("headRefName") or "")
        if m: return int(m.group(1))
    except (OSError, ValueError):
        pass
    try:
        return int(json.load(open(os.path.join(run, "issue.json")))["number"])
    except (OSError, ValueError, KeyError):
        return None


def discover(runs_dir, m, pr_state):
    """Every verify-<PR>-<time> run dir → [{'pr', 'run', 'issue', 'spec', 'sha', 'status': candidate|skip, 'why'}],
    one row per PR (its LATEST complete run — a later NOT FIXED overrides an earlier VERIFIED).
    pr_state(pr) → 'MERGED' | 'OPEN' | 'CLOSED' | None. Eval/label runs (verify-ver-clean-…) are not PRs."""
    latest = {}
    for d in sorted(glob.glob(os.path.join(runs_dir, "verify-*"))):
        mm = re.fullmatch(r"verify-(\d+)-\d{4}-\d\d-\d\dT\d{4}", os.path.basename(d))
        if mm and os.path.exists(os.path.join(d, "proof.json")):        # complete = the judge ran
            latest[int(mm.group(1))] = d
    known, out = known_shas(m), []
    for pr, run in sorted(latest.items()):
        row = {"pr": pr, "run": run, "issue": _issue_of(run), "spec": os.path.join(run, "spec.cjs"), "sha": None, "status": "skip"}
        try:
            proof = json.load(open(os.path.join(run, "proof.json"))).get("proof")
        except ValueError:
            proof = None
        if proof != "VERIFIED": row["why"] = f"proof is {proof}, not VERIFIED"
        elif _report_verdict(run) != "VERIFIED": row["why"] = f"report verdict is {_report_verdict(run)} (downgraded or missing)"
        elif not os.path.exists(row["spec"]): row["why"] = "run has no spec.cjs"
        else:
            row["sha"] = rs.sha(open(row["spec"]).read())
            if row["sha"] in known: row["why"] = f"already curated ({known[row['sha']]})"
            else:
                st = pr_state(pr)
                if st != "MERGED": row["why"] = f"PR is {st or 'unknown'}, not MERGED"
                else: row["status"], row["why"] = "candidate", "verified, merged, not in the suite"
        out.append(row)
    return out


def gh_pr_state(pr):
    p = subprocess.run(["gh", "pr", "view", str(pr), "--json", "state", "-q", ".state"], capture_output=True, text=True)
    return p.stdout.strip() or None


# ---------- harness results ----------
def harness_runs(result_json):
    """→ (statuses per run, assertion names made in EVERY run, assertions of run 1 [{name, expected, pass}])"""
    try:
        runs = json.load(open(result_json)).get("runs", [])
    except (OSError, ValueError):
        return [], set(), []
    names = [set(a["name"] for a in r.get("assertions", [])) for r in runs]
    return [r.get("status", "broken") for r in runs], (set.intersection(*names) if names else set()), (runs[0].get("assertions", []) if runs else [])


# ---------- CLI ----------
def main():
    a = sys.argv[1:]
    cmd = a[0] if a else ""
    suite = os.environ.get("SUITE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "browser", "regression")
    if cmd == "candidates":                      # candidates <runs_dir> [--json out]   → table; exit 0
        rows = discover(a[1], load(suite), gh_pr_state)
        if "--json" in a: json.dump(rows, open(a[a.index("--json") + 1], "w"), indent=1)
        for r in rows:
            print(f"{r['status'].upper():9} PR #{r['pr']} (issue #{r['issue']}) {os.path.basename(r['run'])} — {r['why']}")
        print(f"CANDIDATES={' '.join(str(r['pr']) for r in rows if r['status'] == 'candidate')}")
    elif cmd == "candidate":                     # candidate <runs_dir> <PR>   → SPEC= ISSUE= EVIDENCE= or exit 4 with the reason
        row = next((r for r in discover(a[1], load(suite), gh_pr_state) if r["pr"] == int(a[2])), None)
        if not row or row["status"] != "candidate":
            print(f"WHY={row['why'] if row else 'no complete verify run for this PR'}"); sys.exit(4)
        print(f"SPEC={row['spec']}\nISSUE={row['issue']}\nEVIDENCE={row['run']}")
    elif cmd == "validate":
        bad = validate(load(suite), suite)
        for b in bad: print(f"  BAD {b}")
        print(f"manifest: {len(load(suite)['specs'])} spec(s), {len(active(load(suite)))} active · {'OK' if not bad else f'{len(bad)} problem(s)'}")
        sys.exit(1 if bad else 0)
    elif cmd == "active":                        # one line per runnable spec: <id> <account>
        for e in active(load(suite)): print(e["id"], e["account"])
    elif cmd == "list":
        m = load(suite)
        for e in m["specs"]:
            q = f" — QUARANTINED: {e['quarantine']['reason']}" if e["status"] == "quarantined" else ""
            print(f"{e['id']:44} {e['status']:11} last {e['last_result']['result']:8} flakes {e['flakes']}{q}")
        print(f"{len(m['specs'])} spec(s) · {len(m['rejected'])} candidate(s) rejected")
    elif cmd == "rerun":                         # rerun <result.json>… → how many more runs are needed to classify
        print(needs_rerun([s for p in a[1:] for s in harness_runs(p)[0]]))
    elif cmd == "record":                        # record <id> <at> <run> <result.json>…  → OUTCOME=…
        m = load(suite); statuses, seen = [], None
        for p in a[4:]:
            st, names, _ = harness_runs(p)
            statuses += st or ["broken"]; seen = names if seen is None else seen & names
        out = record(m, a[1], statuses, seen or set(), a[2], a[3]); save(suite, m)
        print(f"OUTCOME={out}\nRUNS={' '.join(statuses)}")
    elif cmd == "unquarantine":
        m = load(suite); unquarantine(m, a[1]); save(suite, m); print(f"{a[1]} is active again")
    else:
        print(__doc__); print("commands: candidates <runs_dir> · candidate <runs_dir> <PR> · validate · active · list · rerun · record · unquarantine <id>   (SUITE=<dir> overrides the suite)")
        sys.exit(2)


if __name__ == "__main__":
    main()
