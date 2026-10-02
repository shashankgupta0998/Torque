"""Deploy decision tests with fakes — run: python3 qa/lib/test_deploy_plan.py  (no servers, no ssh, no agents, $0)"""
import datetime, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deploy_plan import (ABORTED, DEPLOYED, DRY_RUN, NEEDS_HUMAN, ROLLED_BACK, WARNINGS, ci_verdict, decide_after_verify,
                         disk_verdict, migration_action, missing_env_keys, needs_doctor, new_ledger, parse_df,
                         parse_revisions, pending_migrations, preflight_verdict, prunable, release_id, run_pipeline,
                         step, update_ledger)

NEW, OLD = "20261002T120000-aaaaaaa", "20261001T120000-bbbbbbb"
CHECKS_OK = [{"name": "health", "critical": True, "ok": True, "detail": "200"},
             {"name": "login", "critical": True, "ok": True, "detail": "200"},
             {"name": "browser", "critical": False, "ok": True, "detail": "pass"}]

def failing(name):
    return [dict(c, ok=False, detail="500") if c["name"] == name else c for c in CHECKS_OK]


class FakeOps:
    """A fake target. `fail` = step names that fail; health results are consumed in order (deploy, then rollback)."""
    migration_mode = "report"
    def __init__(self, previous=OLD, fail=(), health=(True, True), checks=CHECKS_OK, pending=(), problem=None, mode="report"):
        self.release, self._previous, self.fail = NEW, previous, set(fail)
        self._health, self.checks, self.pending, self.problem, self.migration_mode = list(health), checks, list(pending), problem, mode
        self.calls, self.mutations, self.live, self.ledger = [], [], previous, new_ledger()
        if previous:
            self.ledger = {"current": previous, "releases": [{"id": previous, "result": "deployed"}]}
    def _s(self, name, mutates=False):
        self.calls.append(name)
        if mutates: self.mutations.append(name)
        return step(name not in self.fail, "fake")
    def plan(self): return ["would: preflight", "would: build", "would: switch"]
    def previous(self): return self._previous
    def preflight(self): return self._s("preflight")
    def build(self): return self._s("build", True)
    def ship(self): return self._s("ship", True)
    def migration_check(self):
        self.calls.append("migration_check"); return step("migrate-check" not in self.fail, "fake", pending=self.pending, problem=self.problem)
    def migrate(self): return self._s("migrate", True)
    def switch(self, rel):
        r = self._s("switch", True)
        if r["ok"]: self.live = rel
        return r
    def restart(self, rel): return self._s("restart", True)
    def health(self):
        self.calls.append("health"); return step(self._health.pop(0), "fake")
    def smoke(self):
        self.calls.append("smoke"); return step(all(c["ok"] or not c["critical"] for c in self.checks), "fake", checks=self.checks)
    def record(self, result, live, res):
        self.calls.append("record"); self.mutations.append("record")
        self.ledger = update_ledger(self.ledger, {"id": self.release, "result": result, "previous": self._previous}, live)
        return step(True, result)

def run(ops, **kw):
    logs = []
    return run_pipeline(ops, logs.append, **kw), logs


# ---- the six decision paths the pipeline must get right
def test_happy_path():
    o = FakeOps(); res, _ = run(o)
    assert res["outcome"] == DEPLOYED and res["exit"] == 0 and res["decision"] == "keep"
    assert o.calls == ["preflight", "build", "ship", "migration_check", "switch", "restart", "health", "smoke", "record"]
    assert o.live == NEW and o.ledger["current"] == NEW and o.ledger["releases"][-1]["result"] == "deployed"
    assert not needs_doctor(res["outcome"]), "a clean deploy never spends model tokens"

def test_health_fail_rolls_back():
    o = FakeOps(health=(False, True)); res, _ = run(o)
    assert res["outcome"] == ROLLED_BACK and res["exit"] == 2 and res["failing_step"] == "health"
    assert "smoke" not in o.calls, "no point smoke-testing an app that is not up"
    assert o.live == OLD and o.ledger["current"] == OLD and o.ledger["releases"][-1]["result"] == "rolled_back"
    assert o.calls.count("health") == 2, "the old release must be re-checked after rolling back"
    assert needs_doctor(res["outcome"])

def test_critical_smoke_fail_rolls_back():
    o = FakeOps(checks=failing("login")); res, _ = run(o)
    assert res["outcome"] == ROLLED_BACK and res["failing_step"] == "smoke" and res["decision"] == "rollback"
    assert o.live == OLD and res["exit"] != 0

def test_noncritical_smoke_fail_keeps_and_warns():
    o = FakeOps(checks=failing("browser")); res, _ = run(o)
    assert res["outcome"] == WARNINGS and res["exit"] == 0 and res["decision"] == "keep_warn"
    assert o.live == NEW and any("browser" in w for w in res["warnings"])
    assert o.ledger["releases"][-1]["result"] == "deployed_with_warnings"
    assert not needs_doctor(res["outcome"]) and needs_doctor(res["outcome"], doctor_on_warn=True)

def test_no_previous_release_stops_and_alerts():
    o = FakeOps(previous=None, health=(False,)); res, _ = run(o)
    assert res["outcome"] == NEEDS_HUMAN and res["exit"] == 3 and res["decision"] == "alert_no_previous"
    assert o.calls.count("switch") == 1, "nothing to switch back to — must not try"
    assert o.ledger["releases"][-1]["result"] == "failed_no_previous" and any("no previous release" in w for w in res["warnings"])

def test_dry_run_changes_nothing():
    o = FakeOps(); res, logs = run(o, dry=True)
    assert res["outcome"] == DRY_RUN and res["exit"] == 0
    assert o.calls == [] and o.mutations == [] and o.live == OLD and o.ledger["releases"] == [{"id": OLD, "result": "deployed"}]
    assert any("would: switch" in l for l in logs), "dry run prints the plan"


# ---- the other paths
def test_failure_before_switch_aborts_without_touching_live():
    for name in ("preflight", "build", "ship"):
        o = FakeOps(fail={name}); res, _ = run(o)
        assert res["outcome"] == ABORTED and res["exit"] == 1 and res["failing_step"] == name
        assert "switch" not in o.calls and "record" not in o.calls and o.live == OLD
        assert not needs_doctor(res["outcome"]), "preflight/build failures explain themselves — no model"

def test_restart_failure_rolls_back():
    o = FakeOps(fail={"restart"}, health=(True,)); res, _ = run(o)
    # restart fails for the new release AND (same fake) for the rollback → the rollback itself fails → human now
    assert res["outcome"] == NEEDS_HUMAN and res["exit"] == 3 and any("ROLLBACK FAILED" in w for w in res["warnings"])

def test_rollback_that_does_not_recover_needs_human():
    o = FakeOps(health=(False, False)); res, _ = run(o)
    assert res["outcome"] == NEEDS_HUMAN and res["exit"] == 3
    assert o.ledger["releases"][-1]["result"] == "rollback_failed" and o.ledger["current"] == OLD

def test_migrations_report_mode_never_applies():
    o = FakeOps(pending=[{"rev": "018", "destructive": []}]); res, _ = run(o)
    assert "migrate" not in o.calls and res["outcome"] == WARNINGS and res["migrations"]["action"] == "report"
    assert any("NOT applied" in w for w in res["warnings"])

def test_migrations_apply_mode():
    o = FakeOps(pending=[{"rev": "018", "destructive": []}], mode="apply"); res, _ = run(o)
    assert o.calls.index("migrate") < o.calls.index("switch") and res["outcome"] == DEPLOYED

def test_destructive_migration_stops_before_switch():
    pend = [{"rev": "018", "destructive": ["drops a column"]}]
    o = FakeOps(pending=pend, mode="apply"); res, _ = run(o)
    assert res["outcome"] == ABORTED and "migrate" not in o.calls and "switch" not in o.calls
    o = FakeOps(pending=pend, mode="apply"); res, _ = run(o, allow_destructive=True)
    assert res["outcome"] == DEPLOYED and "migrate" in o.calls

def test_failed_migration_needs_human_and_does_not_switch():
    o = FakeOps(pending=[{"rev": "018", "destructive": []}], mode="apply", fail={"migrate"}); res, _ = run(o)
    assert res["outcome"] == NEEDS_HUMAN and "switch" not in o.calls and o.live == OLD

def test_rollback_after_applied_migration_warns_db_not_rolled_back():
    o = FakeOps(pending=[{"rev": "018", "destructive": []}], mode="apply", health=(False, True)); res, _ = run(o)
    assert res["outcome"] == ROLLED_BACK and any("database is NOT" in w for w in res["warnings"])

def test_database_ahead_of_code_stops():
    o = FakeOps(problem="the database is AHEAD of this code", mode="apply"); res, _ = run(o)
    assert res["outcome"] == ABORTED and "switch" not in o.calls
    o = FakeOps(problem="the database is AHEAD of this code", mode="report"); res, _ = run(o)
    assert res["outcome"] == WARNINGS and "migrate" not in o.calls and any("AHEAD" in w for w in res["warnings"]), \
        "a report-only rehearsal target warns (it never touches the database) instead of blocking"


# ---- pure verdicts
def test_decide_after_verify_table():
    assert decide_after_verify(True, CHECKS_OK, OLD) == "keep"
    assert decide_after_verify(True, failing("browser"), OLD) == "keep_warn"
    assert decide_after_verify(True, failing("login"), OLD) == "rollback"
    assert decide_after_verify(False, [], OLD) == "rollback"
    assert decide_after_verify(False, [], None) == "alert_no_previous"
    assert decide_after_verify(True, failing("login"), None) == "alert_no_previous"

def test_ci_verdict():
    ok = {"name": "backend-tests", "status": "completed", "conclusion": "success"}
    assert ci_verdict([ok, dict(ok, name="frontend-checks")])[0]
    assert not ci_verdict([])[0], "no CI run at all is not green"
    assert not ci_verdict([ok, dict(ok, status="in_progress", conclusion=None)])[0]
    assert not ci_verdict([ok, dict(ok, conclusion="failure")])[0]
    assert ci_verdict([ok, dict(ok, conclusion="skipped")])[0]

def test_env_keys_names_only():
    present = ["DATABASE_URL=", "JWT_SECRET_KEY=", "REDIS_URL="]
    assert missing_env_keys(present, ["DATABASE_URL", "ENCRYPTION_KEY", "JWT_SECRET_KEY"]) == ["ENCRYPTION_KEY"]
    assert missing_env_keys(present, ["DATABASE_URL"]) == []

def test_disk_and_df():
    df = "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/disk3s5 239362496 139329584 74328588 66% /System/Volumes/Data\n"
    assert parse_df(df) == 74328588 // 1024
    assert disk_verdict(5000, 2000)[0] and not disk_verdict(500, 2000)[0]

def test_preflight_verdict_names_failures():
    ok, detail = preflight_verdict([{"name": "git-ref", "ok": True, "detail": ""}, {"name": "ci", "ok": False, "detail": ""}])
    assert not ok and "ci" in detail and "git-ref" not in detail

MIG = {
    "001_init.py": 'revision: str = "001"\ndown_revision: Union[str, None] = None\ndef upgrade():\n    op.create_table("a")\ndef downgrade():\n    op.drop_table("a")\n',
    "002_add.py": 'revision = "002"\ndown_revision = "001"\ndef upgrade() -> None:\n    op.add_column("a", sa.Column("x", sa.Integer))\ndef downgrade() -> None:\n    op.drop_column("a", "x")\n',
    "003_drop.py": 'revision = "003"\ndown_revision = "002"\ndef upgrade() -> None:\n    op.drop_column("a", "x")\n    op.execute("DELETE FROM a")\n',
}

def test_parse_revisions_and_destructive_flag():
    revs = {r["rev"]: r for r in parse_revisions(MIG)}
    assert revs["001"]["down"] is None and revs["002"]["down"] == "001"
    assert revs["001"]["destructive"] == [] and revs["002"]["destructive"] == [], "a drop inside downgrade() is not a destructive UPGRADE"
    assert len(revs["003"]["destructive"]) == 2

def test_pending_migrations():
    revs = parse_revisions(MIG)
    p, head, prob = pending_migrations(revs, "001")
    assert [r["rev"] for r in p] == ["002", "003"] and head == "003" and prob is None
    assert pending_migrations(revs, "003")[0] == []
    assert [r["rev"] for r in pending_migrations(revs, None)[0]] == ["001", "002", "003"], "empty database → everything"
    assert "AHEAD" in pending_migrations(revs, "009")[2]
    branch = dict(MIG, **{"003b.py": 'revision = "003b"\ndown_revision = "002"\ndef upgrade():\n    pass\n'})
    assert "branches" in pending_migrations(parse_revisions(branch), "001")[2]

def test_migration_action():
    revs = parse_revisions(MIG); p = pending_migrations(revs, "001")[0]
    assert migration_action([], None, "apply")[0] == "none"
    assert migration_action(p, None, "report")[0] == "report" and "DESTRUCTIVE" in migration_action(p, None, "report")[1]
    assert migration_action(p, None, "apply")[0] == "stop"
    assert migration_action(p, None, "apply", allow_destructive=True)[0] == "apply"
    assert migration_action(p[:1], None, "apply")[0] == "apply"
    assert migration_action(p, "broken", "apply", True)[0] == "stop"

def test_real_migration_files_parse():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "migrations", "versions")
    files = {f: open(os.path.join(d, f)).read() for f in os.listdir(d) if f.endswith(".py")}
    revs = parse_revisions(files)
    pending, head, prob = pending_migrations(revs, "001")
    assert prob is None and len(revs) == len(files) and head == max(r["rev"] for r in revs) and len(pending) == len(revs) - 1

def test_release_id_and_prune():
    rid = release_id(datetime.datetime(2026, 10, 2, 12, 0, 0), "aaaaaaa1234")
    assert rid == NEW
    led = {"current": "20261005T000000-eeeeeee", "releases": [
        {"id": "20261001T000000-aaaaaaa", "result": "deployed"}, {"id": "20261002T000000-bbbbbbb", "result": "rolled_back"},
        {"id": "20261003T000000-ccccccc", "result": "deployed"}, {"id": "20261004T000000-ddddddd", "result": "deployed"},
        {"id": "20261005T000000-eeeeeee", "result": "deployed"}, {"id": "../../etc", "result": "rolled_back"}]}
    assert prunable(led, 2) == ["20261001T000000-aaaaaaa", "20261002T000000-bbbbbbb", "20261003T000000-ccccccc"]
    assert "20261005T000000-eeeeeee" not in prunable(led, 0), "the live release is never pruned"
    assert all("/" not in i for i in prunable(led, 0)), "ids that are not release ids are never handed to rm"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for n, f in tests:
        f(); print(f"ok  {n}")
    print(f"\n{len(tests)} passed")
