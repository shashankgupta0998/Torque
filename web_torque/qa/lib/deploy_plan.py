#!/usr/bin/env python3
"""Deploy decisions — the state machine and every verdict, as pure code (no I/O, no model).

The pipeline:  preflight → build → ship → migrate → switch → restart → health → smoke → record
`run_pipeline()` drives an `ops` object (real: qa/lib/deploy_run.py · fake: test_deploy_plan.py) and decides,
from the step results alone, whether to keep the release, roll back, or stop and alert a human.
The deploy-doctor agent only EXPLAINS a failure afterwards; it can never change what is decided here.
Tests: python3 qa/lib/test_deploy_plan.py
"""
import re

# ---- outcomes (the only five ways a run can end) and their exit codes
DEPLOYED, WARNINGS, ABORTED, ROLLED_BACK, NEEDS_HUMAN, DRY_RUN = (
    "DEPLOYED", "DEPLOYED WITH WARNINGS", "ABORTED — NOTHING CHANGED", "ROLLED BACK", "NEEDS HUMAN NOW", "DRY RUN")
EXIT = {DEPLOYED: 0, WARNINGS: 0, DRY_RUN: 0, ABORTED: 1, ROLLED_BACK: 2, NEEDS_HUMAN: 3}
RELEASE_ID = re.compile(r"^\d{8}T\d{6}-[0-9a-f]{7}$")


def release_id(now, sha):
    """Timestamp first, so release directories sort by age; sha so you can see what is in one."""
    return f"{now.strftime('%Y%m%dT%H%M%S')}-{sha[:7]}"


# ---- preflight verdicts
def ci_verdict(check_runs):
    """check_runs: [{name, status, conclusion}] for the commit. Green = at least one run, all completed, none failed."""
    if not check_runs:
        return False, "no CI runs found for this commit"
    pending = [c["name"] for c in check_runs if c.get("status") != "completed"]
    if pending:
        return False, "CI still running: " + ", ".join(pending)
    bad = [f"{c['name']}={c.get('conclusion')}" for c in check_runs if c.get("conclusion") not in ("success", "skipped", "neutral")]
    if bad:
        return False, "CI not green: " + ", ".join(bad)
    return True, f"{len(check_runs)} CI check(s) green"


def missing_env_keys(present, required):
    """Names only — the caller never reads values. Returns required names that are absent, in required order."""
    have = {p.rstrip("=").strip() for p in present}
    return [k for k in required if k not in have]


def disk_verdict(free_mb, min_free_mb):
    ok = free_mb >= min_free_mb
    return ok, f"{free_mb} MB free (need {min_free_mb} MB)"


def parse_df(output):
    """Free MB from `df -Pk <path>` (POSIX format: 1024-blocks in column 4 of the last line)."""
    return int(output.strip().splitlines()[-1].split()[3]) // 1024


def preflight_verdict(checks):
    """checks: [{name, ok, detail}]. Every preflight check blocks: nothing has changed yet, so stopping is free."""
    failed = [c["name"] for c in checks if not c["ok"]]
    return not failed, ("all preflight checks pass" if not failed else "preflight failed: " + ", ".join(failed))


# ---- migrations
DESTRUCTIVE = [
    (r"\bop\.drop_table\(", "drops a table"),
    (r"\bop\.drop_column\(", "drops a column"),
    (r"\bop\.rename_table\(", "renames a table (old code will not find it)"),
    (r"\bop\.alter_column\([^)]*new_column_name", "renames a column (old code will not find it)"),
    (r"\bop\.alter_column\([^)]*\btype_\s*=", "changes a column type"),
    (r"\bop\.alter_column\([^)]*nullable\s*=\s*False", "makes a column NOT NULL (fails if rows hold NULL)"),
    (r"(?i)\b(DROP\s+(TABLE|COLUMN|TYPE)|TRUNCATE\b|DELETE\s+FROM)", "raw SQL that deletes schema or data"),
]


def _upgrade_body(source):
    m = re.search(r"^def upgrade\(.*?(?=^def |\Z)", source, re.M | re.S)
    return m.group(0) if m else source


def parse_revisions(files):
    """files: {filename: source}. Static parse of Alembic revision files — nothing is imported or executed."""
    revs = []
    for name, src in sorted(files.items()):
        r = re.search(r"^revision(?:\s*:\s*[^=]+)?\s*=\s*[\"']([^\"']+)[\"']", src, re.M)
        d = re.search(r"^down_revision(?:\s*:\s*[^=]+)?\s*=\s*(?:[\"']([^\"']+)[\"']|None)", src, re.M)
        if not r:
            continue
        body = _upgrade_body(src)
        revs.append({"rev": r.group(1), "down": d.group(1) if d else None, "file": name,
                     "destructive": [why for pat, why in DESTRUCTIVE if re.search(pat, body, re.S)]})
    return revs


def pending_migrations(revs, deployed):
    """The chain of revisions from `deployed` (None = empty database) up to the head of this release.
    Returns (pending oldest→newest, head, problem). problem is set when the chain cannot be trusted."""
    by_down, known = {}, {r["rev"] for r in revs}
    for r in revs:
        by_down.setdefault(r["down"], []).append(r)
    if any(len(v) > 1 for v in by_down.values()):
        return [], None, "migration history branches (two revisions share a parent) — resolve before deploying"
    chain, cur = [], None
    while cur in by_down:
        chain.append(by_down[cur][0]); cur = chain[-1]["rev"]
    head = chain[-1]["rev"] if chain else None
    if len(chain) != len(revs):
        return [], head, "migration history is broken (a revision is not reachable from the first one)"
    if deployed is not None and deployed not in known:
        return [], head, f"the database is at revision {deployed}, which this release does not contain — the database is AHEAD of this code"
    idx = [r["rev"] for r in chain].index(deployed) + 1 if deployed is not None else 0
    return chain[idx:], head, None


def migration_action(pending, problem, mode, allow_destructive=False):
    """mode: 'report' (never touch the database — the local target) or 'apply' (run `alembic upgrade head`).
    Returns (action, detail): none · report · apply · stop."""
    if problem and "AHEAD" in problem and mode != "apply":
        # a rehearsal target borrowing a shared dev database: we change nothing there, so warn instead of blocking
        return "report", problem + " — NOT touched on this target; on an 'apply' target this stops the deploy"
    if problem:
        return "stop", problem
    if not pending:
        return "none", "database is already at this release's head"
    names = ", ".join(r["rev"] for r in pending)
    risky = [f"{r['rev']}: {'; '.join(r['destructive'])}" for r in pending if r["destructive"]]
    if mode != "apply":
        return "report", f"{len(pending)} pending ({names}) — NOT applied on this target; the new code runs against the old schema" + (
            " · DESTRUCTIVE: " + " | ".join(risky) if risky else "")
    if risky and not allow_destructive:
        return "stop", ("destructive migration(s) need a human decision (back up, then re-run with --allow-destructive): "
                        + " | ".join(risky))
    return "apply", f"{len(pending)} to apply ({names})" + (" · destructive, explicitly allowed" if risky else "")


# ---- after the switch: keep, or roll back?
def smoke_verdict(checks):
    """checks: [{name, critical, ok, detail}] → (critical failures, non-critical failures)."""
    crit = [c for c in checks if not c["ok"] and c.get("critical")]
    warn = [c for c in checks if not c["ok"] and not c.get("critical")]
    return crit, warn


def decide_after_verify(health_ok, smoke_checks, previous):
    """THE rollback decision. health_ok False, or any critical smoke check failed → the release must not stay live.
    Returns one of: keep · keep_warn · rollback · alert_no_previous."""
    crit, warn = smoke_verdict(smoke_checks or [])
    if health_ok and not crit:
        return "keep_warn" if warn else "keep"
    return "rollback" if previous else "alert_no_previous"


def needs_doctor(outcome, doctor_on_warn=False):
    """The model runs ONLY when something failed after preflight; a clean deploy costs $0."""
    return outcome in (ROLLED_BACK, NEEDS_HUMAN) or (outcome == WARNINGS and doctor_on_warn)


# ---- ledger (releases.json on the target): what is live, what was live before, how each deploy ended
def new_ledger():
    return {"current": None, "releases": []}


def update_ledger(ledger, entry, live):
    """Append the entry; `live` is the release that is serving traffic after this run (may be the previous one)."""
    out = {"current": live, "releases": list(ledger.get("releases", [])) + [entry]}
    return out


def prunable(ledger, keep):
    """Old release ids safe to delete: never the live one, never the newest `keep` successful ones."""
    good = [r["id"] for r in ledger.get("releases", []) if r.get("result") in ("deployed", "deployed_with_warnings")]
    protect = set(good[-keep:]) | {ledger.get("current")}
    seen, out = set(), []
    for r in ledger.get("releases", []):
        if r["id"] not in protect and r["id"] not in seen and RELEASE_ID.match(r["id"]):
            seen.add(r["id"]); out.append(r["id"])
    return out


# ---- the state machine
def step(ok, detail="", **data):
    return {"ok": bool(ok), "detail": detail, "data": data}


def run_pipeline(ops, say, dry=False, allow_destructive=False):
    """Drive one deploy. `ops` supplies the effects; this function supplies every decision.
    Returns {outcome, exit, failing_step, steps, decision, warnings, release, previous}."""
    res = {"outcome": None, "exit": None, "failing_step": None, "steps": [], "decision": None, "warnings": [],
           "release": ops.release, "previous": None}

    def end(outcome, failing=None):
        res.update(outcome=outcome, exit=EXIT[outcome], failing_step=failing)
        say(f"OUTCOME: {outcome}" + (f" (failed at: {failing})" if failing else ""))
        return res

    def do(name, fn, *a):
        r = fn(*a); r["step"] = name; res["steps"].append(r)
        say(f"{'✓' if r['ok'] else '✗'} {name}: {r['detail']}")
        return r

    if dry:
        for line in ops.plan():
            say(line)
        return end(DRY_RUN)

    # 1-3: nothing on the target changes that a user could see — any failure is a clean abort
    for name in ("preflight", "build", "ship"):
        if not do(name, getattr(ops, name))["ok"]:
            return end(ABORTED, name)
    res["previous"] = previous = ops.previous()

    # 4: migrations — check first, apply only when the target says so and nothing destructive is hiding in them
    m = do("migrate-check", ops.migration_check)
    if not m["ok"]:
        return end(ABORTED, "migrate-check")
    action, detail = migration_action(m["data"].get("pending", []), m["data"].get("problem"), ops.migration_mode, allow_destructive)
    res["migrations"] = {"action": action, "detail": detail}
    say(f"  migrations → {action}: {detail}")
    if action == "stop":
        return end(ABORTED, "migrate-check")
    if action == "report":
        res["warnings"].append("migrations: " + detail)
    if action == "apply" and not do("migrate", ops.migrate)["ok"]:
        # the database may be part-way; the old code is still live. A human must look before anything else runs.
        res["warnings"].append("a migration failed part-way: the old release is still live, but check the database revision by hand")
        return end(NEEDS_HUMAN, "migrate")

    # 5-8: the release goes live, then has to prove itself
    for name in ("switch", "restart"):
        if not do(name, getattr(ops, name), ops.release)["ok"]:
            break
    live_ok = all(s["ok"] for s in res["steps"] if s["step"] in ("switch", "restart"))
    health = do("health", ops.health) if live_ok else step(False, "not checked — switch/restart failed")
    smoke = do("smoke", ops.smoke) if health["ok"] else None
    checks = smoke["data"].get("checks", []) if smoke else []
    res["decision"] = decision = decide_after_verify(health["ok"], checks, previous)
    failing = next((s["step"] for s in res["steps"] if not s["ok"]), None)
    say(f"  decision → {decision}")

    if decision in ("keep", "keep_warn"):
        res["warnings"] += [f"smoke (non-critical): {c['name']} — {c['detail']}" for c in smoke_verdict(checks)[1]]
        outcome = WARNINGS if (decision == "keep_warn" or res["warnings"]) else DEPLOYED
        do("record", ops.record, "deployed_with_warnings" if outcome == WARNINGS else "deployed", ops.release, res)
        return end(outcome)

    if decision == "alert_no_previous":
        res["warnings"].append("no previous release to roll back to — the failing release is still in place")
        do("record", ops.record, "failed_no_previous", ops.release, res)
        return end(NEEDS_HUMAN, failing)

    # rollback: point `current` back, restart, and prove the OLD release is healthy again
    if action == "apply":
        res["warnings"].append("migrations were applied before the failure: the code is rolled back, the database is NOT")
    back = do("rollback-switch", ops.switch, previous)
    back = do("rollback-restart", ops.restart, previous) if back["ok"] else back
    again = do("rollback-health", ops.health) if back["ok"] else step(False)
    if again["ok"]:
        do("record", ops.record, "rolled_back", previous, res)
        return end(ROLLED_BACK, failing)
    res["warnings"].append("ROLLBACK FAILED — the previous release is not healthy either; the site is likely DOWN")
    do("record", ops.record, "rollback_failed", previous, res)
    return end(NEEDS_HUMAN, failing)
