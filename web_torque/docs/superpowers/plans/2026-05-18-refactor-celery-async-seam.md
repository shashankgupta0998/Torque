# Refactor: Celery async-task seam

> Architecture audit, Candidate 1 — deepen the Celery async-job boilerplate.

**Goal:** Replace the duplicated event-loop boilerplate in every async Celery
job with one deep seam — a `celery_async_task` decorator.

**Architecture:** Today eight async tasks across three divergent
implementations: five copy the `new_event_loop` / `try → self.retry` /
`finally loop.close()` ritual; `rag_jobs` uses a latent-bug `asyncio.get_event_loop()`
variant; `scrape_jobs` uses `asyncio.run`. The decorator owns the loop
lifecycle (`asyncio.run`) and log-and-retry behaviour, so each task becomes
just its async core.

---

## Task 1: The `celery_async_task` seam

**Files:**
- Modify: `app/jobs/celery_app.py`
- Test: `tests/test_celery_async_task.py`

The decorator registers an `async def` as a Celery task. The coroutine takes
the task's arguments directly — no `self`, no loop boilerplate. `retry=True`
(default) logs and retries on failure; `retry=False` lets the exception
propagate (fail fast). Extra kwargs (`name`, `max_retries`,
`default_retry_delay`) forward to `celery_app.task`.

## Task 2: Migrate the five retry-on-failure jobs

**Files:** `app/jobs/agent_jobs.py`, `app/jobs/maintenance_jobs.py`,
`app/jobs/buddy_jobs.py`

Each `_async_*` / `_recompute_*` / `_run_all_*` core is absorbed into a
decorated task of the public name. The `(db)`-taking cores tested directly
(`run_checkins`, `collect_summaries`, `compose_summary`) are untouched.

## Task 3: Migrate the fail-fast jobs

**Files:** `app/jobs/rag_jobs.py` (`retry=False` — fixes the
`get_event_loop()` bug as a side effect), `app/jobs/scrape_jobs.py`
(`retry=False`, drops `@shared_task` for the project's `celery_async_task`).

## Task 4: Verify

Run the full suite — all task names are preserved, so the beat schedule and
`.delay()` callers are unaffected.
