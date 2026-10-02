# Deploying Torqe — what `qa/deploy.sh` does, and why

```bash
qa/deploy.sh origin/main --dry-run          # print every step and command; changes nothing
qa/deploy.sh origin/main                    # deploy to the `local` rehearsal target (ports 8013 API / 5183 web)
qa/deploy.sh origin/main --drill health     # fire drill: break the new release on purpose, watch it roll back
qa/deploy.sh status                         # what is live, the last 5 deploys
qa/deploy.sh stop                           # stop the local target's two processes
```
Exit code: `0` deployed (maybe with warnings) · `1` aborted, nothing changed · `2` rolled back · `3` a human is needed now.

## The idea in one paragraph
A deploy replaces running code that people are using. Everything below exists to make that replacement **boring**: check
before touching anything, build somewhere safe, put the new version next to the old one, flip one pointer, prove it works,
and flip the pointer back if it does not. Every decision ("roll back?") is written in code (`qa/lib/deploy_plan.py`, unit-tested),
never left to a person in a hurry or to a model.

## The steps
**1. Preflight — refuse early, while nothing has changed.** Is the ref a real commit, already merged to `main`, with CI green on
GitHub? Is the target reachable and writable, with enough disk? Does the target's env file contain every required setting?
(Only the variable *names* are read — `grep -o '^NAME='` — so secret values never leave the server.) Are Postgres and Redis
accepting connections? A failure here costs nothing: the site was never touched.

**2. Build — on this machine, in a throwaway directory.** `git archive` of exactly that commit (not your working copy with
uncommitted edits), `npm ci` (exact versions from the lockfile), the gate `qa/verify.sh`, then `npm run build` → static files in
`frontend/dist/`. Building away from the server means a broken build never half-overwrites what is live.

**3. Ship — every deploy gets its own directory.**
```
<base>/releases/20261002T191236-faaecd6/   ← one per deploy, never edited afterwards
<base>/releases/20261003T004735-faaecd6/
<base>/current -> releases/20261002T191236-faaecd6   ← the ONE thing that says what is live
<base>/releases.json                         ← the ledger
```
The release links to ONE shared env file outside every release, so secrets are not copied around. On the VM each release also
gets its own Python virtualenv, so rolling back code also rolls back its Python packages.

**4. Migrate — the database is the part you cannot simply flip back.** The pipeline asks the database which Alembic revision it
is at (one read-only `SELECT`) and lists the migration files between that and the release's head. It flags *destructive* ones
(drop/rename a table or column, change a type, make a column NOT NULL, raw DELETE/TRUNCATE): those stop the deploy until a
human has taken a backup and re-runs with `--allow-destructive`. The `local` target is `migrations: report` — it shares your dev
database, so it **never** applies anything, it only tells you. Rollback restores code, never the schema: write migrations that
the previous release can live with (add a column first, use it in a later release, drop the old one later still).

**5. Switch — flip one pointer.** `ln -sfn releases/<new> current` replaces the symlink in one step; there is no moment when
`current` is half old, half new. Rollback is the same command with the old name.

**6. Restart — running processes still hold the old code in memory.** On the VM, systemd restarts the API service (its unit runs
from `<base>/current`) and nginx reloads. Locally, two plain processes are started from the release directory: uvicorn, and
`qa/lib/deploy_static.py`, a tiny stand-in for nginx (serves `dist/`, sends unknown paths to `index.html` for React Router,
forwards `/api` to the API).

**7. Health check — is the process up?** `GET /health` until it answers 200, with retries (an app needs a few seconds to boot).
"Up" is not "working": `/health` touches neither Postgres nor Redis.

**8. Smoke — can a real user use it?** From outside, through the web server, like a browser: the page and its JS bundle load,
`/api` reaches the API, a customer can log in and read their profile, one authenticated read per portal, and one Playwright
spec if the browser tooling is installed. Each check is **critical** (failure → rollback) or not (failure → keep, warn).
Only things that make the product unusable are critical; flaky checks (the browser spec) never are.

**9. Record — the ledger.** `releases.json` gets the ref, sha, time, result, previous release and failing step. `status` reads it.
Old releases are pruned (never the live one, never the newest `keep_releases` good ones).

**Rollback.** Health failed, or a critical smoke check failed → `current` goes back to the previous release, it is restarted,
and its health is checked again. Exit 2. If there is no previous release (the very first deploy), there is nothing to go back to:
stop, keep the evidence, exit 3. If the old release is not healthy either, that is exit 3 too — the site is probably down.

**The deploy-doctor.** Only after a failure, an agent reads a **redacted** evidence bundle (step results, health/smoke output, the
last lines of the service logs — tokens, passwords, emails, phone and Aadhaar-like numbers are removed in code first) and writes
a short report: likely cause with `file:line` evidence, whether the rollback was the right call, next steps. It cannot run
commands or change files, and the runner rejects a report that contradicts what the pipeline recorded or cites lines that do
not exist. The rollback already happened before it starts.

## Targets (`qa/deploy/targets.json`)
Copy `targets.example.json` to `targets.json` (not committed) and adjust. `local` works on this machine today. `vm` is
**UNTESTED** — no server existed when this was written; it builds every ssh/systemd command and shows them with `--dry-run`, and
refuses a real run unless `DEPLOY_VM_UNTESTED_OK=1`.

## When the VM exists (checklist, in order)
1. A `deploy` user that can log in with an ssh **key** (the pipeline uses `BatchMode=yes`: it never waits for a password).
2. `/srv/torqe/` owned by `deploy`; `/srv/torqe/shared/.env` (mode 600) with the production values.
3. PostgreSQL + Redis installed, listening on 127.0.0.1 only.
4. A systemd unit `torqe-api` running `/srv/torqe/current/.venv/bin/python -m uvicorn app.main:app --app-dir /srv/torqe/current --port 8000`.
5. nginx serving `/srv/torqe/current/frontend/dist` with `try_files $uri /index.html` and `location /api { proxy_pass http://127.0.0.1:8000; }`, plus TLS.
6. `deploy` may run exactly `sudo systemctl restart torqe-api` and `sudo systemctl reload nginx` without a password (sudoers).
7. One dedicated smoke account per critical check, credentials exported as `SMOKE_CUSTOMER_EMAIL` / `SMOKE_CUSTOMER_PASSWORD`.
8. Fill in `vm` in `targets.json`, run `qa/deploy.sh origin/main --target vm --dry-run`, read every line, then the real run.
