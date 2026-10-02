"""Smoke suite + targets tests with a fake HTTP server and no ssh — run: python3 qa/lib/test_deploy_smoke.py  ($0)"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_targets as T
from deploy_smoke import browser_check, run_smoke, summary

INDEX = '<html><head><script type="module" src="/assets/index-abc.js"></script></head><body><div id="root"></div></body></html>'
CFG = {"base_url": "http://x", "api_probe": "/api/v1/customers/me", "accounts": [
    {"role": "customer", "email": "c@t", "password": "p", "read": "/api/v1/customers/me", "critical": True},
    {"role": "driver", "email": "d@t", "password": "p", "read": "/api/v1/driver/tasks", "critical": False}]}


def fake(over=None):
    """A healthy site; `over` maps (method, path) → (status, body) to break one thing."""
    calls = []
    def fetch(method, url, headers=None, body=None, timeout=15):
        path = url[len("http://x"):]
        calls.append((method, path, headers))
        if over and (method, path) in over:
            r = over[(method, path)]
            return r.pop(0) if isinstance(r, list) else r
        if path in ("/", "/login"): return 200, INDEX
        if path == "/assets/index-abc.js": return 200, "js"
        if path == "/api/v1/auth/login": return 200, json.dumps({"access_token": "tok"})
        if path.startswith("/api/"):
            return (200, "{}") if headers and headers.get("Authorization") == "Bearer tok" else (401, '{"error":{}}')
        return 404, ""
    fetch.calls = calls
    return fetch


def by_name(checks):
    return {c["name"]: c for c in checks}


def test_healthy_site_all_pass():
    f = fake(); c = run_smoke(CFG, fetch=f, env={})
    assert all(x["ok"] for x in c), c
    assert [x["name"] for x in c] == ["frontend-index", "frontend-bundle", "spa-deep-link", "api-through-proxy",
                                     "login-customer", "read-customer", "login-driver", "read-driver"]
    assert ("GET", "/api/v1/customers/me", {"Authorization": "Bearer tok"}) in f.calls, "the read uses the login token"
    assert "8/8" in summary(c)

def test_critical_tags():
    c = by_name(run_smoke(CFG, fetch=fake(), env={}))
    assert c["frontend-index"]["critical"] and c["api-through-proxy"]["critical"] and c["login-customer"]["critical"]
    assert not c["spa-deep-link"]["critical"] and not c["login-driver"]["critical"]

def test_empty_dist_fails_index_critically():
    c = by_name(run_smoke(CFG, fetch=fake({("GET", "/"): (404, "File not found")}), env={}))
    assert not c["frontend-index"]["ok"] and not c["frontend-bundle"]["ok"]

def test_missing_bundle():
    c = by_name(run_smoke(CFG, fetch=fake({("GET", "/assets/index-abc.js"): (404, "")}), env={}))
    assert c["frontend-index"]["ok"] and not c["frontend-bundle"]["ok"]

def test_api_down_behind_proxy():
    c = by_name(run_smoke(CFG, fetch=fake({("GET", "/api/v1/customers/me"): (502, "API unreachable")}), env={}))
    assert not c["api-through-proxy"]["ok"], "a 502 from the proxy is a failure, a 401 is a healthy API"

def test_login_500_and_read_skipped():
    c = by_name(run_smoke(CFG, fetch=fake({("POST", "/api/v1/auth/login"): (500, "Internal Server Error")}), env={}))
    assert not c["login-customer"]["ok"] and "not checked" in c["read-customer"]["detail"]

def test_rate_limit_waits_once():
    slept = []
    f = fake({("POST", "/api/v1/auth/login"): [(429, "{}"), (200, json.dumps({"access_token": "tok"})), (200, json.dumps({"access_token": "tok"}))]})
    c = by_name(run_smoke(CFG, fetch=f, sleep=slept.append, env={}))
    assert slept == [61] and c["login-customer"]["ok"]

def test_credentials_from_env_names():
    cfg = {**CFG, "accounts": [{"role": "customer", "email_env": "SE", "password_env": "SP", "read": "/api/v1/customers/me", "critical": True}]}
    assert not by_name(run_smoke(cfg, fetch=fake(), env={}))["login-customer"]["ok"]
    assert by_name(run_smoke(cfg, fetch=fake(), env={"SE": "a@b", "SP": "x"}))["login-customer"]["ok"]

def test_browser_check_skips_without_tooling():
    os.environ["DEPLOY_PLAYWRIGHT_MODULES"] = tempfile.mkdtemp()
    r = browser_check("/nonexistent", {"browser_spec": "x.cjs", "base_url": "http://x"}, "/tmp/out", run=lambda *a, **k: 1 / 0)
    assert r["ok"] and "SKIPPED" in r["detail"] and not r["critical"]
    assert browser_check("/q", {"base_url": "http://x"}, "/tmp")["ok"]


# ---- targets: config validation and command construction (nothing is executed, ssh never runs)
EX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "deploy", "targets.example.json")

def test_example_targets_load():
    lt, vt = T.load_target(EX, "local", "/m"), T.load_target(EX, "vm", "/m")
    assert lt["env_file"] == "/m/.env" and lt["base"].startswith(os.path.expanduser("~")) and lt["smoke"]["base_url"] == "http://127.0.0.1:5183"
    assert lt["health"]["url"] == "http://127.0.0.1:8013/health" and lt["migrations"] == "report" and vt["migrations"] == "apply"

def bad_target(**over):
    d = json.load(open(EX)); d["local"].update(over)
    p = tempfile.mktemp(suffix=".json"); json.dump(d, open(p, "w"))
    try:
        T.load_target(p, "local", "/m"); return None
    except T.TargetError as e:
        return str(e)

def test_target_validation():
    assert "base" in bad_target(base="/")
    assert "not allowed" in bad_target(base="/tmp/x; rm -rf ~")
    assert "migrations" in bad_target(migrations="sometimes")
    assert "type" in bad_target(type="k8s")
    assert "no target" in str(_raises(lambda: T.load_target(EX, "prod", "/m")))

def _raises(fn):
    try:
        fn()
    except T.TargetError as e:
        return e

def test_vm_commands_go_through_ssh_batchmode():
    t = T.load_target(EX, "vm", "/m")
    argv = T.target_argv(t, T.c_switch(t, "20261002T120000-aaaaaaa"))
    assert argv[:5] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"] and argv[-2] == "--"
    assert argv[-1] == "ln -sfn releases/20261002T120000-aaaaaaa /srv/torqe/current"
    assert T.c_restart(t) == "sudo systemctl restart torqe-api && sudo systemctl reload nginx"
    assert T.rsync_argv(t, "/b/s", "r1")[-1] == "deploy@203.0.113.10:/srv/torqe/releases/r1/"
    assert T.python_for(t, "r1") == "/srv/torqe/releases/r1/.venv/bin/python", "vm: one venv per release, so rollback rolls back packages"
    assert "journalctl" in T.c_logs(t)["api.log"]

def test_env_keys_command_never_prints_values():
    t = T.load_target(EX, "local", "/m")
    cmd = T.c_env_keys(t)
    assert cmd.startswith("grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' ") and "cat" not in cmd

def test_prune_refuses_non_release_paths():
    t = T.load_target(EX, "local", "/m")
    assert _raises(lambda: T.c_prune(t, ["../../etc"])) is not None
    assert T.c_prune(t, ["20261001T000000-aaaaaaa"]).startswith("rm -rf -- ")

def test_dry_run_plan_mentions_every_step_and_untested_vm():
    t = T.load_target(EX, "vm", "/m")
    text = "\n".join(T.plan_lines(t, "main", "a" * 40, "20261002T120000-aaaaaaa", "/b/s", "/q/static.py"))
    for word in ("preflight", "build", "ship", "migrate", "switch", "restart", "health", "smoke", "record", "rollback", "UNTESTED"):
        assert word in text, word
    assert "alembic upgrade head" in text
    lt = T.load_target(EX, "local", "/m")
    assert "alembic upgrade" not in "\n".join(T.plan_lines(lt, "main", "a" * 40, "r", "/b", "/s")), "report target never shows an upgrade"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for n, f in tests:
        f(); print(f"ok  {n}")
    print(f"\n{len(tests)} passed")
