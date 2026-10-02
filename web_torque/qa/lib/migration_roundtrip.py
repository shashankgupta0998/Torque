#!/usr/bin/env python3
"""up → down → up round trip of a PR's migrations on a THROWAWAY database. Proves what static analysis cannot:
the migrations really apply, downgrade() really restores the previous schema, and re-applying gives the same schema.

  $TORQE_VENV/bin/python qa/lib/migration_roundtrip.py <PR worktree>/web_torque <base head revision | ""> <out.txt>
  env TORQE_ENV_FILE = the TRUSTED checkout's .env (credentials + the other settings the app needs to import)

First line of <out.txt> (and stdout):  ROUNDTRIP: PASS | FAIL | SKIPPED — <what happened>
Exit code is always 0; the runner turns FAIL into a deterministic BLOCKING finding.

Safety (the dev database is never a target):
  · only a server on localhost is used; the scratch database is created with a unique name `torqe_migrt_<time>_<pid>`,
    must not exist beforehand, and is the only database this script ever drops (WITH FORCE, in a finally block)
  · DATABASE_URL is overridden to the scratch database for every alembic call; after the first upgrade the script
    checks that `alembic_version` exists IN THE SCRATCH database, and that the dev database's schema fingerprint is unchanged
  · SKIPPED (never FAIL) when there is no env file, no local server, no CREATEDB right, or the PR's code cannot be imported
Limit: the scratch database is EMPTY — failures that need existing rows (NOT NULL without default, duplicate keys
for a unique index, long locks) are not exercised here; the static checks and the reviewer cover those.
"""
import asyncio, os, re, subprocess, sys, time

LOG = []
SNAPSHOT = """
select 'column ' || table_name || '.' || column_name || ' ' || data_type || '/' || udt_name || ' len=' || coalesce(character_maximum_length::text, '-')
       || ' num=' || coalesce(numeric_precision::text, '-') || ',' || coalesce(numeric_scale::text, '-') || ' null=' || is_nullable
       || ' default=' || coalesce(column_default, '-')
  from information_schema.columns where table_schema = 'public' and table_name <> 'alembic_version'
union all select 'index ' || tablename || ' ' || indexdef from pg_indexes where schemaname = 'public' and tablename <> 'alembic_version'
union all select 'constraint ' || conrelid::regclass::text || ' ' || conname || ' ' || pg_get_constraintdef(oid)
  from pg_constraint where connamespace = 'public'::regnamespace and conrelid::regclass::text <> 'alembic_version'
"""
FINGERPRINT = "select count(*)::text || ':' || coalesce(sum(hashtext(table_name || column_name || data_type))::text, '0') from information_schema.columns where table_schema = 'public'"


def read_env(path):
    env = {}
    for line in open(path):
        m = re.match(r"\s*([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
        if m and not line.lstrip().startswith("#"):
            env[m.group(1)] = m.group(2).strip("'\"")
    return env


def parse_url(url):
    m = re.match(r"^postgresql(?:\+\w+)?://([^:@/]+)(?::([^@]*))?@([^:/]+)(?::(\d+))?/([\w-]+)", url or "")
    return dict(zip(("user", "password", "host", "port", "database"), m.groups())) if m else None


def alembic(root, env, *args):
    p = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=root, env=env, capture_output=True, text=True, timeout=300)
    LOG.append(f"$ alembic {' '.join(args)}  → exit {p.returncode}\n{(p.stdout + p.stderr)[-3000:]}")
    err = ""
    if p.returncode:
        lines = [l.strip() for l in (p.stderr or p.stdout).splitlines() if l.strip()]
        err = next((l for l in reversed(lines) if re.match(r"[\w.]*(Error|Exception)\b", l)), lines[-1] if lines else "no output")
    return p.returncode == 0, re.sub(r"\s+", " ", err)[:300]


def diff(a, b, label_a, label_b):
    only_a, only_b = sorted(a - b), sorted(b - a)
    parts = [f"only {label_a}: {x}" for x in only_a[:4]] + [f"only {label_b}: {x}" for x in only_b[:4]]
    more = len(only_a) + len(only_b) - len(parts)
    return "; ".join(parts) + (f"; … {more} more" if more > 0 else "")


async def run(root, base_head, envfile):
    if not envfile or not os.path.isfile(envfile):
        return "SKIPPED — no trusted env file (TORQE_ENV_FILE) with DATABASE_URL"
    env = read_env(envfile)
    u = parse_url(env.get("DATABASE_URL"))
    if not u:
        return "SKIPPED — DATABASE_URL in the env file is not a PostgreSQL URL"
    if u["host"] not in ("localhost", "127.0.0.1", "::1"):
        return f"SKIPPED — DATABASE_URL points at {u['host']}, not a local server; a remote database is never used"
    try:
        import asyncpg
    except ImportError:
        return "SKIPPED — asyncpg is not importable in this Python (run with the project's venv)"
    conn_args = dict(user=u["user"], password=u["password"], host=u["host"], port=int(u["port"] or 5432), timeout=5)
    scratch, dev = f"torqe_migrt_{int(time.time())}_{os.getpid()}", u["database"]
    assert re.fullmatch(r"torqe_migrt_\d+_\d+", scratch) and scratch != dev
    try:
        admin = await asyncpg.connect(database="postgres", **conn_args)
    except Exception as e:
        return f"SKIPPED — no local PostgreSQL reachable ({type(e).__name__})"
    created = False
    try:
        if await admin.fetchval("select 1 from pg_database where datname = $1", scratch):
            return f"SKIPPED — scratch database name {scratch} already exists"
        try:
            await admin.execute(f'CREATE DATABASE "{scratch}"')
            created = True
        except Exception as e:
            return f"SKIPPED — cannot create a scratch database ({type(e).__name__}: {str(e)[:80]})"
        LOG.append(f"created scratch database {scratch} (dev database {dev} is never a target)")

        async def dev_fingerprint():
            try:
                c = await asyncpg.connect(database=dev, **conn_args)
                try: return await c.fetchval(FINGERPRINT)
                finally: await c.close()
            except Exception:
                return None
        before = await dev_fingerprint()

        async def snapshot():
            c = await asyncpg.connect(database=scratch, **conn_args)
            try: return {r[0] for r in await c.fetch(SNAPSHOT)}, await c.fetchval("select to_regclass('public.alembic_version') is not null")
            finally: await c.close()

        url = re.sub(r"/[\w-]+(\?.*)?$", f"/{scratch}", env["DATABASE_URL"])
        run_env = {**{k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR")}, **env,
                   "DATABASE_URL": url, "PYTHONPATH": root, "PYTHONDONTWRITEBYTECODE": "1"}
        steps = []

        def result(kind, msg):
            return f"{kind} — {msg}" + (f" [after: {' · '.join(steps)}]" if steps and kind == "FAIL" else "")

        s0 = None
        if base_head:
            ok, err = alembic(root, run_env, "upgrade", base_head)
            if not ok:
                kind = "SKIPPED" if re.search(r"ModuleNotFoundError|ImportError|ValidationError", err) else "FAIL"
                return result(kind, f"`alembic upgrade {base_head}` (the schema BEFORE this change) failed: {err}")
            s0, in_scratch = await snapshot()
            if not in_scratch:
                return result("FAIL", "migrations did not run in the scratch database (alembic_version missing there) — DATABASE_URL override is not honoured; stopped")
            steps.append(f"up→{base_head}")
        ok, err = alembic(root, run_env, "upgrade", "head")
        if not ok:
            kind = "SKIPPED" if not base_head and re.search(r"ModuleNotFoundError|ImportError|ValidationError", err) else "FAIL"
            return result(kind, f"`alembic upgrade head` failed: {err}")
        s1, in_scratch = await snapshot()
        if not in_scratch:
            return result("FAIL", "migrations did not run in the scratch database (alembic_version missing there) — stopped")
        steps.append("up→head")
        if not base_head:
            msg = "PASS", f"all migrations apply to an empty database ({len(s1)} schema objects); no new revision to take down, so downgrade was not exercised"
        else:
            ok, err = alembic(root, run_env, "downgrade", base_head)
            if not ok:
                return result("FAIL", f"`alembic downgrade {base_head}` failed: {err}")
            s2, _ = await snapshot()
            steps.append(f"down→{base_head}")
            if s2 != s0:
                return result("FAIL", "downgrade() does not restore the previous schema — " + diff(s2, s0, "after downgrade", "before upgrade"))
            ok, err = alembic(root, run_env, "upgrade", "head")
            if not ok:
                return result("FAIL", f"second `alembic upgrade head` (after the downgrade) failed: {err}")
            s3, _ = await snapshot()
            steps.append("up→head")
            if s3 != s1:
                return result("FAIL", "re-applying after a downgrade gives a different schema — " + diff(s3, s1, "second upgrade", "first upgrade"))
            msg = "PASS", (f"{' · '.join(steps)} on an EMPTY scratch database: downgrade restores the previous schema exactly "
                           f"({len(s0)} objects) and re-upgrade reproduces it ({len(s1)} objects). Not exercised: existing rows, locks, duration")
        after = await dev_fingerprint()
        if before != after:
            LOG.append(f"WARNING dev database fingerprint changed during the run: {before} → {after}")
            return f"{msg[0]} — {msg[1]} · WARNING: the dev database schema changed during the run (see log) — investigate"
        return f"{msg[0]} — {msg[1]}"
    finally:
        if created:
            try:
                await admin.execute(f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)')
                gone = not await admin.fetchval("select 1 from pg_database where datname = $1", scratch)
                LOG.append(f"dropped scratch database {scratch}: {'ok' if gone else 'STILL EXISTS'}")
            except Exception as e:
                LOG.append(f"LEFTOVER DATABASE {scratch} — drop failed: {e}")
        await admin.close()


def main():
    root, base_head, out = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        res = asyncio.run(run(os.path.abspath(root), base_head, os.environ.get("TORQE_ENV_FILE", "")))
    except subprocess.TimeoutExpired as e:
        res = f"FAIL — {' '.join(e.cmd[2:])} did not finish in {e.timeout:.0f}s"
    except Exception as e:                               # the checker itself broke — never a verdict on the PR
        res = f"SKIPPED — round-trip harness error: {type(e).__name__}: {str(e)[:200]}"
    if any("LEFTOVER DATABASE" in l for l in LOG):
        res += " · LEFTOVER scratch database — drop it by hand (see log)"
    line = "ROUNDTRIP: " + res
    open(out, "w").write(line + "\n\n" + "\n".join(LOG) + "\n")
    print(line)


if __name__ == "__main__":
    main()
