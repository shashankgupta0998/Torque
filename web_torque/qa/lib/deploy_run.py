#!/usr/bin/env python3
"""The real deploy operations (the effects). Every DECISION lives in deploy_plan.py; every COMMAND in deploy_targets.py.

  deploy_run.py <git-ref> --target local|vm --targets <targets.json> --run <run-dir> [--dry-run] [--allow-destructive]
                          [--drill health|smoke]        (local only: break the new release on purpose to rehearse a rollback)
  deploy_run.py --status|--stop --target local --targets <targets.json>
Writes <run>/result.json always, and <run>/bundle/ (redacted evidence for the deploy-doctor) when something failed.
Exit code: 0 deployed (maybe with warnings) / dry run · 1 aborted, nothing changed · 2 rolled back · 3 needs a human now
"""
import argparse, datetime, glob, json, os, shutil, signal, socket, subprocess, sys, time

LIB = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LIB)
import deploy_targets as T
from deploy_plan import (ABORTED, DEPLOYED, DRY_RUN, ci_verdict, disk_verdict, missing_env_keys, new_ledger, parse_df, parse_revisions,
                         pending_migrations, preflight_verdict, prunable, release_id, run_pipeline, step, update_ledger)
from deploy_redact import write_bundle
from deploy_smoke import browser_check, run_smoke, summary as smoke_summary

QA = os.path.dirname(LIB)
MAIN = os.path.dirname(QA)                                   # web_torque/ of the trusted checkout


def sh(argv, cwd=None, timeout=900, input=None, env=None):
    try:
        p = subprocess.run(argv, cwd=cwd, input=input, capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s"
    except FileNotFoundError as e:
        return 127, "", str(e)


class Ops:
    def __init__(self, t, ref, run_dir, drill=None, now=None):
        self.t, self.ref, self.run, self.drill = t, ref, run_dir, drill
        self.repo = sh(["git", "-C", MAIN, "rev-parse", "--show-toplevel"])[1].strip()
        rc, out, _ = sh(["git", "-C", self.repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        self.sha = out.strip() if rc == 0 else None
        self.started = now or datetime.datetime.now()
        self.release = release_id(self.started, self.sha) if self.sha else None
        self.stage = os.path.join(t["build_dir"], self.release) if self.release else None
        self.migration_mode = t["migrations"]
        self.static_py = os.path.join(LIB, "deploy_static.py")
        self.live = None
        self.failed_logs, self.health_log, self.pending, self.head, self.build_log = {}, [], [], None, os.path.join(run_dir, "build.log")

    # ---- plumbing
    def on_target(self, cmd, input=None, timeout=300):
        return sh(T.target_argv(self.t, cmd), input=input, timeout=timeout)

    def _log(self, title, rc, out, err):
        with open(self.build_log, "a") as f:
            f.write(f"\n$ {title}\n{out}{err}\n[exit {rc}]\n")

    def _build(self, title, argv, cwd=None, timeout=900, env=None):
        rc, out, err = sh(argv, cwd=cwd, timeout=timeout, env=env)
        self._log(title, rc, out, err)
        return rc == 0

    def ledger(self):
        rc, out, _ = self.on_target(T.c_read_ledger(self.t))
        try:
            return json.loads(out) if out.strip() else new_ledger()
        except ValueError:
            return new_ledger()

    def previous(self):
        cur = self.ledger().get("current")
        if cur and cur != self.release and self.on_target(T.c_release_exists(self.t, cur))[0] == 0:
            return cur
        return None

    def plan(self):
        return T.plan_lines(self.t, self.ref, self.sha, self.release, self.stage, self.static_py)

    # ---- 1. preflight
    def preflight(self):
        t, pol, checks = self.t, self.t["policy"], []
        def add(name, ok, detail): checks.append({"name": name, "ok": bool(ok), "detail": detail})
        add("git-ref", self.sha, f"{self.ref} → {self.sha[:7]}" if self.sha else f"{self.ref} does not resolve to a commit")
        if self.sha:
            if pol["require_merged_to_main"]:
                sh(["git", "-C", self.repo, "fetch", "-q", "origin", "main"], timeout=60)
                ok = sh(["git", "-C", self.repo, "merge-base", "--is-ancestor", self.sha, "origin/main"])[0] == 0
                add("merged-to-main", ok, "commit is on origin/main" if ok else "commit is NOT on origin/main — only merged code is deployed")
            else:
                add("merged-to-main", True, "SKIPPED by target policy")
            if pol["require_ci_green"]:
                rc, out, err = sh(["gh", "api", f"repos/{{owner}}/{{repo}}/commits/{self.sha}/check-runs"], cwd=self.repo, timeout=60)
                try:
                    runs = [{"name": c["name"], "status": c["status"], "conclusion": c["conclusion"]} for c in json.loads(out)["check_runs"]] if rc == 0 else None
                except (ValueError, KeyError):
                    runs = None
                ok, detail = ci_verdict(runs) if runs is not None else (False, "could not read CI status from GitHub (gh)")
                add("ci-green", ok, detail)
            else:
                add("ci-green", True, "SKIPPED by target policy")
        tools = [x for x in ("git", "node", "npm", "rsync", "curl", "tar") if not shutil.which(x)]
        add("build-tools", not tools, "git, node, npm, rsync, curl, tar present" if not tools else "missing on this machine: " + ", ".join(tools))
        if t["type"] == "local":
            p = t["base"]
            while not os.path.exists(p): p = os.path.dirname(p)
            ok = os.access(p, os.W_OK)
            add("target-reachable", ok, f"{t['base']} is writable" if ok else f"cannot write under {p}")
        else:
            ok = self.on_target(T.c_reachable(t), timeout=30)[0] == 0
            add("target-reachable", ok, f"ssh {t['user']}@{t['host']} ok, {t['base']} writable" if ok else f"cannot reach {t['host']} over ssh, or {t['base']} is missing/not writable")
        if checks[-1]["ok"]:
            rc, out, _ = self.on_target(T.c_disk(t))
            try:
                ok, detail = disk_verdict(parse_df(out), t["min_free_mb"])
            except (ValueError, IndexError):
                ok, detail = False, "could not read free disk space"
            add("disk", ok, detail)
            rc, out, _ = self.on_target(T.c_env_keys(t))
            miss = missing_env_keys(out.split(), t["required_env"])
            add("env-keys", rc == 0 and not miss, f"{len(t['required_env'])} required names present in the env file" if rc == 0 and not miss
                else ("env file not readable: " + t["env_file"] if rc != 0 and not out else "missing from the env file: " + ", ".join(miss)))
            for d in t["depends_on"]:
                ok = self.on_target(T.c_tcp(d["host"], d["port"]), timeout=20)[0] == 0
                add(f"reach-{d['name']}", ok, f"{d['host']}:{d['port']} " + ("accepts connections" if ok else "REFUSED — is it running?"))
        if t["type"] == "local":
            py_ok = os.access(t["python"], os.X_OK)
            add("python", py_ok, t["python"] if py_ok else f"{t['python']} is not an executable Python")
            for name, port in (("api", t["api_port"]), ("web", t["web_port"])):
                busy, ours = _listening(port), self._our_pid(name)
                add(f"port-{port}", not busy or ours, "free" if not busy else (f"held by our previous release (pid {ours})" if ours else "BUSY — held by a process this pipeline did not start"))
        ok, detail = preflight_verdict(checks)
        for c in checks:
            print(f"    {'✓' if c['ok'] else '✗'} {c['name']}: {c['detail']}")
        return step(ok, detail, checks=checks)

    # ---- 2. build (on this machine, in a throwaway directory outside the repo)
    def build(self):
        s, pol = self.stage, self.t["policy"]
        if os.path.exists(s): shutil.rmtree(s)
        os.makedirs(s)
        ar = subprocess.Popen(["git", "-C", self.repo, "archive", self.sha, "web_torque"], stdout=subprocess.PIPE)
        tar = subprocess.run(["tar", "-x", "-C", s, "--strip-components=1"], stdin=ar.stdout, capture_output=True, text=True)
        ar.wait(); self._log("git archive | tar -x", tar.returncode or ar.returncode, tar.stdout, tar.stderr)
        if tar.returncode or ar.returncode or not os.path.isdir(os.path.join(s, "app")):
            return step(False, "could not extract the commit (see build.log)")
        fe = os.path.join(s, "frontend")
        if not self._build("npm ci", ["npm", "ci", "--no-audit", "--no-fund"], cwd=fe):
            return step(False, "npm ci failed (see build.log)")
        gate = "gate SKIPPED by target policy"
        if pol["run_gate"]:
            env = {**os.environ, "TORQE_VENV": os.path.dirname(os.path.dirname(self.t.get("python", ""))) or ""}
            if not self._build("qa/verify.sh", ["bash", "qa/verify.sh"], cwd=s, timeout=1200, env=env):
                return step(False, "the gate (qa/verify.sh) FAILED on this commit (see build.log)")
            gate = "gate VERIFY: PASS"
        if not self._build("npm run build", ["npm", "run", "build"], cwd=fe) or not os.path.isfile(os.path.join(fe, "dist", "index.html")):
            return step(False, "frontend build failed (see build.log)")
        json.dump({"id": self.release, "ref": self.ref, "sha": self.sha, "built_at": self.started.isoformat(timespec="seconds")},
                  open(os.path.join(s, "RELEASE.json"), "w"), indent=2)
        files = {os.path.basename(f): open(f).read() for f in glob.glob(os.path.join(s, "migrations", "versions", "*.py"))}
        self.revs = parse_revisions(files)
        size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(os.path.join(fe, "dist")) for f in fs) // 1024
        return step(True, f"frontend built ({size} KB dist) · {gate} · {len(self.revs)} migration file(s)")

    # ---- 3. ship
    def ship(self):
        t, rid = self.t, self.release
        if self.on_target(T.c_mkdirs(t, rid))[0] != 0:
            return step(False, "could not create the release directory on the target")
        if not self._build("rsync", T.rsync_argv(t, self.stage, rid)):
            return step(False, "rsync failed (see build.log)")
        if self.on_target(T.c_link_env(t, rid))[0] != 0:
            return step(False, "could not link the env file into the release")
        rc, out, err = self.on_target(T.c_deps(t, rid), timeout=900)
        self._log("backend dependencies", rc, out, err)
        if rc != 0:
            return step(False, "backend dependencies are not satisfied on the target (see build.log)")
        return step(True, f"release {rid} is on the target at {T.rel(t, rid)}")

    # ---- 4. migrations
    def migration_check(self):
        rc, out, err = self.on_target(T.c_db_revision(self.t, self.release), input=T.DB_REVISION_PY, timeout=60)
        self._log("database revision (read-only SELECT)", rc, out, err)
        found = [l[len("REVISION="):].strip() for l in out.splitlines() if l.startswith("REVISION=")]
        if rc != 0 or not found:
            return step(False, "could not ask the database for its revision (see build.log — is the database reachable from the target?)")
        deployed = found[-1] or None
        self.pending, self.head, problem = pending_migrations(self.revs, deployed)
        return step(True, f"database at {deployed or 'no revision (empty)'} · release head {self.head} · {len(self.pending)} pending",
                    pending=self.pending, problem=problem, deployed=deployed, head=self.head)

    def migrate(self):
        rc, out, err = self.on_target(T.c_alembic_upgrade(self.t, self.release), timeout=900)
        self._log("alembic upgrade head", rc, out, err)
        return step(rc == 0, "alembic upgrade head " + ("ok" if rc == 0 else "FAILED (see build.log)"))

    # ---- 5/6. switch + restart
    def switch(self, rid):
        rc, _, err = self.on_target(T.c_switch(self.t, rid))
        if rc == 0: self.live = rid
        return step(rc == 0, f"current → releases/{rid}" if rc == 0 else f"could not move the symlink: {err.strip()[:120]}")

    def restart(self, rid):
        if self.t["type"] == "vm":
            rc, out, err = self.on_target(T.c_restart(self.t), timeout=120)
            if rc != 0: self._snapshot_logs()
            return step(rc == 0, "systemd restarted the API, web server reloaded" if rc == 0 else f"restart failed: {(out + err).strip()[:160]}")
        self.stop_local()
        drill = self.drill if rid == self.release else None        # a drill only ever breaks the NEW release
        env = {**os.environ, "NO_COLOR": "1", "PYTHON_COLORS": "0"}
        if drill == "health":
            env["JWT_SECRET_KEY"] = ""                              # the app refuses to start without a real secret
        web = T.local_web_argv(self.t, rid, self.static_py, sys.executable)
        if drill == "smoke":
            empty = os.path.join(self.t["base"], "run", "empty"); os.makedirs(empty, exist_ok=True)
            web[web.index("--dir") + 1] = empty                     # web server up, but nothing to serve
        try:
            self._start("api", T.local_api_argv(self.t, rid), T.rel(self.t, rid), env)
            self._start("web", web, T.rel(self.t, rid), dict(os.environ))
        except OSError as e:
            return step(False, f"could not start a process: {e}")
        for _ in range(100):                                         # the web server only has to bind a port; wait for it
            if _listening(self.t["web_port"]) or not self._our_pid("web"): break
            time.sleep(0.1)
        if not _listening(self.t["web_port"]):
            self._snapshot_logs()
            return step(False, f"the web server did not start listening on :{self.t['web_port']}")
        return step(True, f"started API :{self.t['api_port']} and web :{self.t['web_port']} from releases/{rid}" + (f" (DRILL: {drill})" if drill else ""))

    # ---- local process control (systemd's job on a vm)
    def _run_dir(self):
        return os.path.join(self.t["base"], "run")

    def _our_pid(self, name):
        """The pid in <base>/run/<name>.pid — only if it is alive AND its command line mentions our base directory."""
        try:
            pid = int(open(os.path.join(self._run_dir(), f"{name}.pid")).read().strip())
        except (OSError, ValueError):
            return None
        rc, out, _ = sh(["ps", "-p", str(pid), "-o", "command="])
        return pid if rc == 0 and self.t["base"] in out else None

    def _start(self, name, argv, cwd, env):
        os.makedirs(self._run_dir(), exist_ok=True)
        log = os.path.join(self._run_dir(), f"{name}.log")
        if os.path.exists(log): os.replace(log, log + ".1")          # keep the previous run's log for comparison
        with open(log, "w") as f:
            p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        open(os.path.join(self._run_dir(), f"{name}.pid"), "w").write(str(p.pid))

    def stop_local(self):
        stopped = []
        for name in ("api", "web"):
            pid = self._our_pid(name)
            if not pid: continue
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):
                if not _alive(pid): break
                time.sleep(0.1)
            else:
                os.kill(pid, signal.SIGKILL)
            stopped.append(f"{name} (pid {pid})")
        for _ in range(30):                                          # wait until the ports are really free again
            if not any(_listening(self.t[k]) for k in ("api_port", "web_port")): break
            time.sleep(0.1)
        return stopped

    # ---- 7/8. health + smoke
    def health(self):
        h, last = self.t["health"], "?"
        self.health_log.append(f"--- health check of releases/{self.live}")
        for i in range(1, int(h["retries"]) + 1):
            rc, out, _ = self.on_target(T.c_health(self.t), timeout=30)
            last = out.strip() or "000"
            self.health_log.append(f"try {i}: HTTP {last}")
            if last == "200":
                return step(True, f"{h['url']} → 200 after {i} tr{'y' if i == 1 else 'ies'}")
            if self.t["type"] == "local" and not self._our_pid("api"):
                self.health_log.append("the API process has exited"); break
            time.sleep(float(h["interval_s"]))
        self._snapshot_logs()
        return step(False, f"{h['url']} never returned 200 ({i} tries, last HTTP {last}" + (", process exited)" if "exited" in self.health_log[-1] else ")"))

    def smoke(self):
        cfg = self.t["smoke"]
        self.checks = run_smoke(cfg, browser=lambda: browser_check(QA, cfg, os.path.join(self.run, "browser")))
        json.dump(self.checks, open(os.path.join(self.run, "smoke.json"), "w"), indent=2, ensure_ascii=False)
        for c in self.checks:
            print(f"    {'✓' if c['ok'] else '✗'} {'critical' if c['critical'] else 'warn    '} {c['name']}: {c['detail']}")
        ok = not any(not c["ok"] and c["critical"] for c in self.checks)
        if not all(c["ok"] for c in self.checks): self._snapshot_logs()
        return step(ok, smoke_summary(self.checks), checks=self.checks)

    def _snapshot_logs(self):
        """Grab the service logs at the moment of failure — before a rollback restarts things and overwrites them."""
        if self.failed_logs: return
        for name, cmd in T.c_logs(self.t).items():
            self.failed_logs["logs/" + name] = self.on_target(cmd, timeout=30)[1]

    # ---- 9. record
    def record(self, result, live, res):
        t = self.t
        entry = {"id": self.release, "ref": self.ref, "sha": self.sha, "target": t["name"], "result": result, "previous": res.get("previous"),
                 "failing_step": next((s["step"] for s in res["steps"] if not s["ok"]), None), "alembic_head": self.head,
                 "migrations": res.get("migrations", {}).get("action"), "started": self.started.isoformat(timespec="seconds"),
                 "finished": datetime.datetime.now().isoformat(timespec="seconds"), "drill": self.drill}
        led = update_ledger(self.ledger(), entry, live)
        rc, _, err = self.on_target(T.c_write_ledger(t), input=json.dumps(led, indent=2) + "\n")
        if rc != 0:
            return step(False, f"could not write the ledger: {err.strip()[:120]}")
        old = prunable(led, int(t["keep_releases"])) if result.startswith("deployed") else []
        if old:
            self.on_target(T.c_prune(t, old))
        return step(True, f"ledger: {result}, live = {live}" + (f" · pruned {len(old)} old release(s)" if old else ""))

    def cleanup(self):
        if self.stage and os.path.isdir(self.stage) and os.path.dirname(self.stage) == self.t["build_dir"]:
            shutil.rmtree(self.stage, ignore_errors=True)

    def bundle(self, res):
        files = dict(self.failed_logs)
        files["health.txt"] = "\n".join(self.health_log)
        if os.path.exists(self.build_log):
            files["build.log"] = open(self.build_log, errors="replace").read()
        if getattr(self, "checks", None):
            files["smoke.json"] = json.dumps(self.checks, indent=2, ensure_ascii=False)
        files["migrations.json"] = json.dumps({"mode": self.migration_mode, "release_head": self.head, **res.get("migrations", {}),
                                               "pending": [{"rev": r["rev"], "file": r["file"], "destructive": r["destructive"]} for r in self.pending]}, indent=2)
        summary = {"target": self.t["name"], "target_type": self.t["type"], "ref": self.ref, "sha": self.sha, "release": self.release,
                   "previous": res.get("previous"), "outcome": res["outcome"], "failing_step": res["failing_step"], "decision": res["decision"],
                   "steps": [{"step": s["step"], "ok": s["ok"], "detail": s["detail"]} for s in res["steps"]], "warnings": res["warnings"],
                   "drill": self.drill}
        return write_bundle(os.path.join(self.run, "bundle"), summary, files)


def _listening(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", int(port))) == 0


def _alive(pid):
    try:
        os.kill(pid, 0); return True
    except OSError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref", nargs="?"); ap.add_argument("--target", default="local"); ap.add_argument("--targets", required=True)
    ap.add_argument("--run"); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--allow-destructive", action="store_true")
    ap.add_argument("--drill", choices=["health", "smoke"]); ap.add_argument("--stop", action="store_true"); ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    try:
        t = T.load_target(a.targets, a.target, MAIN)
    except T.TargetError as e:
        print(f"FAILED: {e}"); return 1

    if a.stop or a.status:
        if t["type"] != "local" and a.stop:
            print("FAILED: --stop only manages the local target's processes; on a vm use systemctl"); return 1
        ops = Ops(t, "HEAD", a.run or "/tmp")
        if a.stop:
            print("stopped: " + (", ".join(ops.stop_local()) or "nothing was running")); return 0
        if t["type"] == "vm" and os.environ.get("DEPLOY_VM_UNTESTED_OK") != "1":
            print("FAILED: the vm target is UNTESTED; --status would ssh to it. Set DEPLOY_VM_UNTESTED_OK=1 once the VM exists."); return 1
        led = ops.ledger()
        print(f"target {t['name']} · live release: {led.get('current')} · {len(led.get('releases', []))} deploy(s) recorded")
        for r in led.get("releases", [])[-5:]:
            print(f"  {r['id']}  {r['result']:<24} {r['ref']}" + (f"  (failed at {r['failing_step']})" if r.get("failing_step") else ""))
        if t["type"] == "local":
            for name in ("api", "web"):
                print(f"  {name}: " + (f"running (pid {ops._our_pid(name)})" if ops._our_pid(name) else "not running"))
        return 0

    if not a.ref or not a.run:
        ap.error("ref and --run are required")
    if a.drill and t["type"] != "local":
        print("FAILED: --drill breaks a release on purpose; it is only allowed on the local target"); return 1
    if t["type"] == "vm" and not a.dry_run and os.environ.get("DEPLOY_VM_UNTESTED_OK") != "1":
        print("FAILED: the vm target is UNTESTED (no VM existed when this was written). Read qa/deploy/README.md, run --dry-run first, "
              "then set DEPLOY_VM_UNTESTED_OK=1 to run it for real."); return 1
    os.makedirs(a.run, exist_ok=True)
    ops = Ops(t, a.ref, a.run, a.drill)
    if not ops.sha and a.dry_run:
        print(f"FAILED: {a.ref} does not resolve to a commit"); return 1
    if not ops.sha:                                             # let preflight report it like every other failed check
        ops.release, ops.stage = "unresolved", None

    def say(msg):
        print(msg, flush=True)
    try:
        res = run_pipeline(ops, say, dry=a.dry_run, allow_destructive=a.allow_destructive)
    finally:
        ops.cleanup()
    res["target"], res["ref"], res["sha"], res["drill"] = t["name"], a.ref, ops.sha, a.drill
    if res["outcome"] == ABORTED and any(s["step"] == "ship" and s["ok"] for s in res["steps"]):
        ops.on_target(T.c_prune(t, [ops.release]))             # shipped but never went live and is not in the ledger: remove it
        say(f"removed the unused release directory {ops.release}")
    for w in res["warnings"]:
        say(f"WARNING: {w}")
    if res["outcome"] not in (DEPLOYED, DRY_RUN) and any(s["step"] in ("switch", "restart", "health", "smoke", "migrate") for s in res["steps"]):
        res["bundle"] = os.path.join(a.run, "bundle"); ops.bundle(res)
    json.dump(res, open(os.path.join(a.run, "result.json"), "w"), indent=2, default=str)
    return res["exit"]


if __name__ == "__main__":
    sys.exit(main())
