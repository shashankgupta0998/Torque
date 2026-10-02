#!/usr/bin/env python3
"""Deploy targets: load + validate the target config, and BUILD (never run) every command a deploy needs.

Two target types share one directory layout on the target machine:
    <base>/releases/<id>/      one directory per deploy (code + built frontend); never edited after it is shipped
    <base>/current             symlink → the release that is live. "Switch" and "rollback" only move this link.
    <base>/releases.json       the ledger: what is live, what was live before, how each deploy ended
  local — <base> is a scratch directory on this machine; the app is started as two plain processes (pid files in <base>/run)
  vm    — <base> is on a server reached over ssh; the app is a systemd service. UNTESTED: no VM exists yet.
Everything here returns strings/argv lists so it can be unit-tested and printed by --dry-run. Tests: test_deploy_targets.py
"""
import json, os, re, shlex

q = shlex.quote
DEFAULTS = {
    "min_free_mb": 2000, "keep_releases": 5, "migrations": "report",
    "required_env": ["DATABASE_URL", "REDIS_URL", "ENCRYPTION_KEY", "JWT_SECRET_KEY"],
    "depends_on": [], "policy": {},
    "health": {"retries": 20, "interval_s": 1.5},
}
POLICY = {"require_merged_to_main": True, "require_ci_green": True, "run_gate": True}
REQUIRED = {"local": ["base", "env_file", "python", "api_port", "web_port"],
            "vm": ["base", "env_file", "host", "user", "api_service", "web_service"]}
SAFE = re.compile(r"^[A-Za-z0-9_.@:/~+-]+$")          # config values end up in shell commands — keep them boring


class TargetError(Exception):
    pass


def load_target(path, name, main):
    """Read targets JSON, expand {MAIN} and ~, apply defaults, validate. Raises TargetError with a plain reason."""
    try:
        raw = json.load(open(path))
    except (OSError, ValueError) as e:
        raise TargetError(f"cannot read {path}: {e}")
    if name not in raw or not isinstance(raw[name], dict):
        raise TargetError(f"no target '{name}' in {path} (have: {', '.join(k for k in raw if not k.startswith('_'))})")
    t = {**DEFAULTS, **{k: v for k, v in raw[name].items() if not k.startswith("_")}}
    t["name"], t["policy"] = name, {**POLICY, **t.get("policy", {})}
    t["health"] = {**DEFAULTS["health"], **t.get("health", {})}
    if t.get("type") not in REQUIRED:
        raise TargetError(f"target '{name}': type must be 'local' or 'vm'")
    missing = [k for k in REQUIRED[t["type"]] if not t.get(k)]
    if missing:
        raise TargetError(f"target '{name}': missing {', '.join(missing)}")
    for k in ("base", "env_file", "python", "build_dir"):
        if t.get(k):
            t[k] = t[k].replace("{MAIN}", main)
            if t["type"] == "local" or k == "build_dir":
                t[k] = os.path.expanduser(t[k])
    t.setdefault("build_dir", os.path.expanduser("~/.cache/torqe-deploy/build"))
    for k in ("base", "env_file", "python", "host", "user", "api_service", "web_service", "build_dir"):
        if t.get(k) and not SAFE.match(str(t[k])):
            raise TargetError(f"target '{name}': {k} contains characters that are not allowed in a deploy path/name")
    if not os.path.isabs(t["base"]) or t["base"].rstrip("/") in ("", "/", os.path.expanduser("~")):
        raise TargetError(f"target '{name}': base must be an absolute directory of its own")
    if t["migrations"] not in ("report", "apply"):
        raise TargetError(f"target '{name}': migrations must be 'report' or 'apply'")
    if t["type"] == "local":
        t["health"].setdefault("url", f"http://127.0.0.1:{t['api_port']}/health")
        t.setdefault("smoke", {}).setdefault("base_url", f"http://127.0.0.1:{t['web_port']}")
    if not t["health"].get("url") or not t.get("smoke", {}).get("base_url"):
        raise TargetError(f"target '{name}': health.url and smoke.base_url are required")
    return t


# ---- transport: how a command string reaches the target
def ssh_argv(t, cmd):
    """UNTESTED against a real host. BatchMode: never hang on a password prompt — key auth or fail."""
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-p", str(t.get("ssh_port", 22)),
            f"{t['user']}@{t['host']}", "--", cmd]


def target_argv(t, cmd):
    return ["bash", "-c", cmd] if t["type"] == "local" else ssh_argv(t, cmd)


def rsync_argv(t, stage, rid):
    """Copy the built release to the target. node_modules is build-time only; a venv is machine-specific."""
    dest = f"{rel(t, rid)}/"
    args = ["rsync", "-a", "--delete", "--exclude", "frontend/node_modules", "--exclude", ".venv", "--exclude", "qa/runs",
            "--exclude", "__pycache__"]
    if t["type"] == "vm":
        args += ["-z", "-e", f"ssh -o BatchMode=yes -p {t.get('ssh_port', 22)}"]
        dest = f"{t['user']}@{t['host']}:{dest}"
    return args + [stage.rstrip("/") + "/", dest]


# ---- paths
def rel(t, rid):
    return f"{t['base']}/releases/{rid}"


def python_for(t, rid):
    """local: one shared virtualenv (the dev one, read-only use) · vm: a virtualenv inside each release, so rollback
    also rolls back the Python packages."""
    return t["python"] if t["type"] == "local" else f"{rel(t, rid)}/.venv/bin/python"


# ---- commands run ON the target (through bash -c locally, through ssh on a vm)
def c_reachable(t):
    return f"test -d {q(t['base'])} && test -w {q(t['base'])}"


def c_disk(t):
    return f"df -Pk {q(t['base'])} 2>/dev/null || df -Pk {q(os.path.dirname(t['base'].rstrip('/')) or '/')}"


def c_env_keys(t):
    """Prints the NAMES of the variables set in the env file — `grep -o` stops at '=', so values never leave the target."""
    return f"grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' {q(t['env_file'])}"


def c_tcp(host, port):
    return f"(exec 3<>/dev/tcp/{q(str(host))}/{int(port)}) 2>/dev/null"


def c_mkdirs(t, rid):
    return f"mkdir -p {q(rel(t, rid))} {q(t['base'] + '/run')}"


def c_link_env(t, rid):
    """The app reads <release>/.env. Secrets live in ONE shared file outside every release; each release links to it."""
    return f"ln -sfn {q(t['env_file'])} {q(rel(t, rid) + '/.env')}"


def c_deps(t, rid):
    r = rel(t, rid)
    if t["type"] == "vm":
        return f"python3 -m venv {q(r + '/.venv')} && {q(r + '/.venv/bin/pip')} install --quiet -r {q(r + '/requirements.txt')}"
    return f"{q(t['python'])} -c 'import fastapi, uvicorn, alembic, sqlalchemy, asyncpg, redis'"


DB_REVISION_PY = """import asyncio, sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings
async def main():
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.connect() as c:
        try:
            print("REVISION=" + ((await c.execute(sa.text("SELECT version_num FROM alembic_version"))).scalar() or ""))
        except sa.exc.ProgrammingError:
            print("REVISION=")
    await engine.dispose()
asyncio.run(main())
"""


def c_db_revision(t, rid):
    """Read-only: one SELECT on alembic_version, run with the release's own settings (script DB_REVISION_PY on stdin).
    Not `alembic current`: that fails when the database is at a revision this release does not contain — exactly the
    case we most need to detect."""
    return f"cd {q(rel(t, rid))} && {q(python_for(t, rid))} -"


def c_alembic_upgrade(t, rid):
    return f"cd {q(rel(t, rid))} && {q(python_for(t, rid))} -m alembic upgrade head"


def c_switch(t, rid):
    return f"ln -sfn {q('releases/' + rid)} {q(t['base'] + '/current')}"


def c_release_exists(t, rid):
    return f"test -d {q(rel(t, rid))}"


def c_restart(t):
    """vm only. The systemd unit runs uvicorn from <base>/current, so a restart picks up whatever `current` points at."""
    return f"sudo systemctl restart {q(t['api_service'])} && sudo systemctl reload {q(t['web_service'])}"


def c_health(t):
    return f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 5 {q(t['health']['url'])}"


def c_logs(t, lines=80):
    if t["type"] == "vm":
        return {"api.log": f"sudo journalctl -u {q(t['api_service'])} -n {int(lines)} --no-pager"}
    return {f: f"tail -n {int(lines)} {q(t['base'] + '/run/' + f)} 2>/dev/null" for f in ("api.log", "web.log")}


def c_read_ledger(t):
    return f"cat {q(t['base'] + '/releases.json')} 2>/dev/null || true"


def c_write_ledger(t):
    """Ledger JSON arrives on stdin; write-then-rename so a crash never leaves half a file."""
    p = t["base"] + "/releases.json"
    return f"cat > {q(p + '.tmp')} && mv -f {q(p + '.tmp')} {q(p)}"


def c_prune(t, rids):
    from deploy_plan import RELEASE_ID
    bad = [r for r in rids if not RELEASE_ID.match(r)]
    if bad:
        raise TargetError(f"refusing to delete non-release paths: {bad}")
    return "rm -rf -- " + " ".join(q(rel(t, r)) for r in rids)


# ---- local service control (what systemd does on a vm) — argv, never a shell string
def local_api_argv(t, rid):
    return [t["python"], "-m", "uvicorn", "app.main:app", "--app-dir", rel(t, rid), "--host", "127.0.0.1", "--port", str(t["api_port"])]


def local_web_argv(t, rid, static_py, python="python3"):
    """Stand-in for nginx: serves the built frontend and forwards /api to the API (qa/lib/deploy_static.py)."""
    return [python, static_py, "--dir", rel(t, rid) + "/frontend/dist", "--port", str(t["web_port"]),
            "--api", f"http://127.0.0.1:{t['api_port']}"]


def plan_lines(t, ref, sha, rid, stage, static_py, previous="<the release in releases.json 'current'>"):
    """The --dry-run output: every step, why it exists, and the exact commands. Nothing here is executed."""
    def on(cmd):
        return "    $ " + " ".join(q(a) if i > 3 and t["type"] == "vm" else a for i, a in enumerate(target_argv(t, cmd))) \
            if t["type"] == "vm" else f"    $ {cmd}"
    pol, L = t["policy"], []
    L.append(f"DRY RUN — target '{t['name']}' ({t['type']}{', UNTESTED: no VM exists yet' if t['type'] == 'vm' else ''}) · ref {ref} → {sha[:7]} · release {rid}")
    L.append("1. preflight — refuse early, while nothing has changed")
    L.append(f"    $ git rev-parse --verify {ref}^{{commit}}")
    L.append(f"    $ git merge-base --is-ancestor {sha[:7]} origin/main" + ("" if pol["require_merged_to_main"] else "      (SKIPPED by target policy)"))
    L.append(f"    $ gh api repos/{{owner}}/{{repo}}/commits/{sha[:7]}/check-runs" + ("" if pol["require_ci_green"] else "      (SKIPPED by target policy)"))
    L += [on(c_reachable(t)), on(c_disk(t)), on(c_env_keys(t)) + "      (names only — values are never read)"]
    L += [on(c_tcp(d["host"], d["port"])) + f"      ({d['name']} reachable from the target?)" for d in t["depends_on"]]
    L.append("2. build — on THIS machine, in a throwaway directory")
    L.append(f"    $ git archive {sha[:7]} web_torque | tar -x -C {stage} --strip-components=1")
    L.append(f"    $ (cd {stage}/frontend && npm ci)")
    L.append(f"    $ (cd {stage} && qa/verify.sh)" + ("" if pol["run_gate"] else "      (SKIPPED by target policy)"))
    L.append(f"    $ (cd {stage}/frontend && npm run build)      → frontend/dist/")
    L.append("3. ship — copy the release into its own timestamped directory on the target")
    L += [on(c_mkdirs(t, rid)), "    $ " + " ".join(q(a) for a in rsync_argv(t, stage, rid)), on(c_link_env(t, rid)), on(c_deps(t, rid))]
    L.append("4. migrate — which Alembic revisions are between the database and this release?")
    L.append(on(c_db_revision(t, rid)) + "      (stdin: a 10-line script, one read-only SELECT on alembic_version)")
    if t["migrations"] == "apply":
        L.append(on(c_alembic_upgrade(t, rid)) + "      (only if something is pending and nothing is destructive)")
    else:
        L.append("    (this target is 'report': pending migrations are listed, NEVER applied)")
    L.append("5. switch — point `current` at the new release")
    L.append(on(c_switch(t, rid)))
    L.append("6. restart — the running processes still hold the old code until restarted")
    if t["type"] == "vm":
        L.append(on(c_restart(t)))
    else:
        L.append(f"    stop the pids in {t['base']}/run/*.pid (only if they are ours), then start:")
        L.append("    $ " + " ".join(local_api_argv(t, rid)))
        L.append("    $ " + " ".join(local_web_argv(t, rid, static_py)))
    L.append(f"7. health — up to {t['health']['retries']} tries, {t['health']['interval_s']}s apart")
    L.append(on(c_health(t)))
    L.append(f"8. smoke — from this machine against {t['smoke']['base_url']}: frontend index + asset, API through the proxy, "
             f"login + one authenticated read for {len(t['smoke'].get('accounts', []))} account(s), one browser spec if Playwright is installed")
    L.append("9. record — append this deploy to the ledger")
    L += [on(c_read_ledger(t)), on(c_write_ledger(t)) + "      (JSON on stdin)"]
    L.append("if health fails or a CRITICAL smoke check fails → automatic rollback, exit 2:")
    L.append(f"    previous = {previous}")
    L.append(on(f"ln -sfn releases/<previous> {q(t['base'] + '/current')}") + "      then restart + health again")
    L.append("    no previous release → nothing to roll back to: stop, alert, exit 3")
    return L
