# Phase 0 — Observability (Sentry) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire Sentry error tracking into the FastAPI app so production errors are captured, gated cleanly on a configured DSN, and carry the request trace id.

**Architecture:** A small, testable `init_sentry()` function in `app/core/observability.py` reads `settings.SENTRY_DSN` — a no-op when empty (local/test/CI), a real `sentry_sdk.init` when set. `app/main.py` calls it once at startup. The existing `TraceIdMiddleware` tags the Sentry scope with each request's trace id so captured events are traceable back to logs.

**Tech Stack:** Python 3.12, FastAPI, `sentry-sdk[fastapi]` (already in `requirements.txt`), pytest.

**Covers GitHub issue:** #5 (Sentry + observability wiring).

**Scope note:** Plan 2 of the staged effort. Self-contained. The critical-path flow tests (issues #3, #4) are Plan 3 — they require a Redis test fixture in the harness first, which Plan 3 will add.

---

### Task 1: Add the `SENTRY_DSN` configuration setting

**Files:**
- Modify: `web_torque/app/config.py`
- Modify: `web_torque/.env.example`

- [ ] **Step 1: Add the setting to `Settings`**

In `web_torque/app/config.py`, inside the `Settings` class, after the Redis section, add:

```python
    # ── Observability ─────────────────────────────────────────────────────
    SENTRY_DSN: str = ""  # empty = Sentry disabled (local dev / tests / CI)
```

- [ ] **Step 2: Document it in `.env.example`**

In `web_torque/.env.example`, after the Redis entry, add:

```
# ── Observability ─────────────────────────────────────────────────────
# Sentry error tracking. Leave empty to disable (local dev).
SENTRY_DSN=
```

- [ ] **Step 3: Verify config imports cleanly**

Run: `cd web_torque && python3 -c "from app.config import settings; print(settings.SENTRY_DSN == '')"`
Expected: prints `True`.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/config.py .env.example
git commit -m "feat: add SENTRY_DSN configuration setting"
```

---

### Task 2: The `init_sentry()` function

**Files:**
- Create: `web_torque/app/core/observability.py`
- Test: `web_torque/tests/test_observability.py`

A testable initialization function: no-op without a DSN, real `sentry_sdk.init` with one. PII is never sent — Torque handles sensitive customer data.

- [ ] **Step 1: Write the failing test**

Create `web_torque/tests/test_observability.py`:

```python
"""Tests for Sentry observability initialization."""
import sentry_sdk

from app.core.observability import init_sentry

_FAKE_DSN = "https://examplePublicKey@o0.ingest.sentry.io/0"


def test_init_sentry_is_noop_without_dsn(monkeypatch):
    calls = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    init_sentry(dsn="")
    assert calls == []


def test_init_sentry_initializes_with_dsn(monkeypatch):
    calls = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    init_sentry(dsn=_FAKE_DSN)
    assert len(calls) == 1
    assert calls[0]["dsn"] == _FAKE_DSN
    assert calls[0]["send_default_pii"] is False
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd web_torque && python3 -m pytest tests/test_observability.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.observability'`.

- [ ] **Step 3: Create `web_torque/app/core/observability.py`**

```python
"""Sentry error-tracking initialization.

A no-op when no DSN is configured (local dev, tests, CI). PII is never sent —
Torque handles sensitive customer data, so send_default_pii is always False.
"""
from __future__ import annotations

import sentry_sdk

from app.config import settings


def init_sentry(dsn: str | None = None) -> None:
    """Initialize Sentry if a DSN is available.

    Args:
        dsn: explicit DSN; when None, falls back to settings.SENTRY_DSN.
    """
    resolved = dsn if dsn is not None else settings.SENTRY_DSN
    if not resolved:
        return
    sentry_sdk.init(
        dsn=resolved,
        send_default_pii=False,
        traces_sample_rate=0.0,
    )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd web_torque && python3 -m pytest tests/test_observability.py -v`
Expected: PASS — both tests green.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/core/observability.py tests/test_observability.py
git commit -m "feat: add testable init_sentry() observability helper"
```

---

### Task 3: Wire `init_sentry()` into application startup

**Files:**
- Modify: `web_torque/app/main.py`

- [ ] **Step 1: Call `init_sentry()` at startup**

In `web_torque/app/main.py`, add this import alongside the other `app.*` imports near the top:

```python
from app.core.observability import init_sentry
```

Then, immediately before the `app = FastAPI(` line, add:

```python
# ── Observability — initialize Sentry before the app is created ───────
init_sentry()
```

- [ ] **Step 2: Verify the app still imports and the suite still passes**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — all tests green (the harness smoke test confirms the app still starts; `init_sentry()` is a no-op with no DSN configured).

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add app/main.py
git commit -m "feat: initialize Sentry at application startup"
```

---

### Task 4: Tag the Sentry scope with the request trace id

**Files:**
- Modify: `web_torque/app/middleware/trace_id.py`
- Test: `web_torque/tests/test_observability.py`

So a captured Sentry event can be traced back to the request's `X-Trace-Id`. `sentry_sdk.set_tag` is safe to call even when Sentry is not initialized (it is a no-op on the default hub).

- [ ] **Step 1: Write the failing test**

Append to `web_torque/tests/test_observability.py`:

```python
async def test_request_trace_id_is_tagged_on_sentry_scope(client, monkeypatch):
    tags: dict[str, str] = {}
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda key, value: tags.__setitem__(key, value))

    resp = await client.get("/health")

    assert resp.status_code == 200
    assert tags.get("trace_id") == resp.headers["X-Trace-Id"]
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd web_torque && python3 -m pytest tests/test_observability.py -v -k trace_id`
Expected: FAIL — `tags` is empty; the middleware does not yet tag the Sentry scope.

- [ ] **Step 3: Tag the trace id in `TraceIdMiddleware`**

In `web_torque/app/middleware/trace_id.py`:
- Add `import sentry_sdk` to the imports.
- In `dispatch`, immediately after `request.state.trace_id = tid`, add:

```python
        sentry_sdk.set_tag("trace_id", tid)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd web_torque && python3 -m pytest tests/test_observability.py -v -k trace_id`
Expected: PASS.

- [ ] **Step 5: Run the full suite to confirm no regression**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/middleware/trace_id.py tests/test_observability.py
git commit -m "feat: tag Sentry scope with request trace id"
```

---

## Definition of Done

- [ ] `SENTRY_DSN` is a configurable setting; documented in `.env.example`
- [ ] `init_sentry()` is a no-op without a DSN and initializes Sentry with one; `send_default_pii=False` always
- [ ] `app/main.py` calls `init_sentry()` at startup
- [ ] Every request tags the Sentry scope with its trace id
- [ ] `cd web_torque && pytest -v` runs green (full suite)
- [ ] GitHub issue #5 can be closed
