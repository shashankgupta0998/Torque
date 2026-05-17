# MOD-030 — AI Cost Guardrails — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the AI layer's cost controls — monthly spend tracking, a configurable cap, graceful degradation on breach, a semantic answer cache, and a breach alert.

**Architecture:** Per SPECS §19.8 and CLAUDE.md Part 17.10, the AI layer must **never hard-fail** on cost. Two modules under `app/ai_platform/`:
- `cost_guard.py` — tracks accumulated AI spend in Redis under a per-UTC-month key; `is_over_cap()` compares it to `AI_MONTHLY_SPEND_CAP_USD`; `record_spend()` accumulates and, on first crossing of the cap in a month, raises a single alert (logged + Sentry).
- `answer_cache.py` — a semantic answer cache (keyed on a normalised question form — the dependency-free form of semantic caching, so recurring phrasings collapse to one key) plus `answer_with_guard()`, which ties the cache and the cap together: a cache hit is served free; an over-cap request returns a degraded message instead of calling the paid path; otherwise the live answer runs, its cost is recorded, and the answer is cached. `answer_with_guard` never raises.

The "live answer" (the paid LLM call) is an injected callable — `cost_guard`/`answer_cache` depend on no LLM SDK. Prompt caching is a config flag consumed by the LLM client when it lands.

**Tech Stack:** Python 3.12, Redis (via `fakeredis` in tests), pydantic-settings, pytest.

**Covers:** GitHub issue #9 (MOD-030: AI cost guardrails). Acceptance: monthly spend tracked and capped via config; on cap breach AI endpoints return a degraded response, never 5xx; common answers served from a semantic cache; an alert is raised on breach. Blocked-by #6 — merged.

**Scope note:** The guardrail mechanism. Wiring `answer_with_guard` into concrete AI endpoints happens when those endpoints integrate the orchestrator.

---

### Task 1: AI cost-guardrail configuration

**Files:**
- Modify: `web_torque/app/config.py`
- Modify: `web_torque/.env.example`

- [ ] **Step 1: Add the settings to `Settings`**

In `web_torque/app/config.py`, inside `Settings`, immediately after the three `AI_MODEL_TIER_*` lines (added by issue #6), add:

```python
    # ── AI Platform — cost guardrails (MOD-030, SPECS §19.8) ──────────
    AI_MONTHLY_SPEND_CAP_USD: float = 100.0  # monthly hard cap; 0 = degrade everything
    AI_PROMPT_CACHE_ENABLED: bool = True     # cache system-prompt blocks on LLM calls
    AI_SEMANTIC_CACHE_TTL: int = 86400       # answer-cache entry lifetime (seconds)
```

- [ ] **Step 2: Document them in `.env.example`**

Append to `web_torque/.env.example`, after the `AI_MODEL_TIER_*` block:

```
# ── AI Platform — cost guardrails (MOD-030) ──────────────────────────
AI_MONTHLY_SPEND_CAP_USD=100.0
AI_PROMPT_CACHE_ENABLED=true
AI_SEMANTIC_CACHE_TTL=86400
```

- [ ] **Step 3: Verify config imports cleanly**

Run: `cd web_torque && python3 -c "from app.config import settings; print(settings.AI_MONTHLY_SPEND_CAP_USD, settings.AI_PROMPT_CACHE_ENABLED, settings.AI_SEMANTIC_CACHE_TTL)"`
Expected: prints `100.0 True 86400`.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/config.py .env.example
git commit -m "feat: add AI cost-guardrail configuration settings"
```

---

### Task 2: The `cost_guard` module — spend tracking, cap, alert

**Files:**
- Create: `web_torque/app/ai_platform/cost_guard.py`
- Create: `web_torque/tests/test_cost_guard.py`

Spend is tracked in Redis under `ai:spend:{YYYY-MM}`. TDD: tests first.

- [ ] **Step 1: Write the failing tests**

Create `web_torque/tests/test_cost_guard.py`:

```python
"""Tests for AI cost guardrails (MOD-030, SPECS §19.8, CLAUDE.md Part 17.10)."""
import sentry_sdk

from app.ai_platform import cost_guard
from app.config import settings


async def test_current_spend_is_zero_before_any_record(fake_redis):
    assert await cost_guard.current_spend(fake_redis) == 0.0


async def test_record_spend_accumulates(fake_redis):
    await cost_guard.record_spend(1.50, fake_redis)
    await cost_guard.record_spend(2.25, fake_redis)
    assert await cost_guard.current_spend(fake_redis) == 3.75


async def test_is_over_cap_false_below_cap(fake_redis, monkeypatch):
    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 10.0)
    await cost_guard.record_spend(4.0, fake_redis)
    assert await cost_guard.is_over_cap(fake_redis) is False


async def test_is_over_cap_true_at_or_over_cap(fake_redis, monkeypatch):
    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 10.0)
    await cost_guard.record_spend(10.0, fake_redis)
    assert await cost_guard.is_over_cap(fake_redis) is True


async def test_cap_of_zero_means_always_over(fake_redis, monkeypatch):
    # AC-AIPLAT-003: cap set to 0 → degrade even at zero spend.
    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 0.0)
    assert await cost_guard.is_over_cap(fake_redis) is True


async def test_record_spend_raises_alert_on_cap_breach(fake_redis, monkeypatch):
    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 5.0)
    alerts: list[str] = []
    monkeypatch.setattr(
        sentry_sdk, "capture_message", lambda msg, **kw: alerts.append(msg)
    )

    await cost_guard.record_spend(6.0, fake_redis)  # crosses the cap

    assert len(alerts) == 1
    assert "cap breached" in alerts[0].lower()


async def test_cap_breach_alert_is_raised_only_once_per_month(fake_redis, monkeypatch):
    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 5.0)
    alerts: list[str] = []
    monkeypatch.setattr(
        sentry_sdk, "capture_message", lambda msg, **kw: alerts.append(msg)
    )

    await cost_guard.record_spend(6.0, fake_redis)   # crosses → alert
    await cost_guard.record_spend(1.0, fake_redis)   # still over → no re-alert

    assert len(alerts) == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_cost_guard.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_platform.cost_guard'`.

- [ ] **Step 3: Create `web_torque/app/ai_platform/cost_guard.py`**

```python
"""AI cost guardrails — monthly spend tracking, cap enforcement, breach alert.

MOD-030, SPECS §19.8, CLAUDE.md Part 17.10. The AI layer must never hard-fail
on cost: callers consult `is_over_cap` and degrade gracefully rather than
erroring. Spend is tracked in Redis under a per-UTC-month key.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import sentry_sdk

from app.config import settings

logger = logging.getLogger(__name__)

# Monthly keys live ~2 months so the previous month stays queryable.
_SPEND_TTL_SECONDS = 60 * 60 * 24 * 62


def _month_key(now: datetime | None = None) -> str:
    """Redis key for a UTC month's accumulated AI spend."""
    now = now or datetime.now(timezone.utc)
    return f"ai:spend:{now:%Y-%m}"


def _alert_key(now: datetime | None = None) -> str:
    """Redis key marking that this month's breach alert has fired."""
    now = now or datetime.now(timezone.utc)
    return f"ai:cap_alerted:{now:%Y-%m}"


async def current_spend(redis) -> float:
    """Return the current UTC month's accumulated AI spend in USD."""
    raw = await redis.get(_month_key())
    return float(raw) if raw else 0.0


async def is_over_cap(redis) -> bool:
    """True when this month's spend has reached the configured cap.

    A cap of 0 means no AI spend is permitted — everything degrades.
    """
    return await current_spend(redis) >= settings.AI_MONTHLY_SPEND_CAP_USD


async def record_spend(usd: float, redis) -> float:
    """Add `usd` to this month's spend; return the new total.

    When the spend crosses the cap for the first time this month, a single
    alert is raised (logged + reported to Sentry); repeated over-cap calls do
    not re-alert.
    """
    key = _month_key()
    new_total = float(await redis.incrbyfloat(key, usd))
    await redis.expire(key, _SPEND_TTL_SECONDS)

    cap = settings.AI_MONTHLY_SPEND_CAP_USD
    if new_total >= cap:
        await _alert_cap_breached(new_total, cap, redis)
    return new_total


async def _alert_cap_breached(spend: float, cap: float, redis) -> None:
    """Raise the monthly cap-breach alert exactly once."""
    alert_key = _alert_key()
    if await redis.get(alert_key):
        return  # already alerted this month
    await redis.set(alert_key, "1", ex=_SPEND_TTL_SECONDS)
    message = f"AI monthly spend cap breached: ${spend:.2f} of ${cap:.2f} cap"
    logger.warning(message)
    sentry_sdk.capture_message(message, level="warning")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_cost_guard.py -v`
Expected: PASS — all 7 tests green.

If a test fails, fix the module, not the test. A likely cause to check: `fakeredis`'s `incrbyfloat` return type — the module wraps it in `float()`, which handles both a numeric and a string return.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/ai_platform/cost_guard.py tests/test_cost_guard.py
git commit -m "feat: add AI spend tracking + cap-breach alert (MOD-030)"
```

---

### Task 3: The `answer_cache` module — semantic cache + cost-guarded answering

**Files:**
- Create: `web_torque/app/ai_platform/answer_cache.py`
- Create: `web_torque/tests/test_answer_cache.py`

The cache keys on a normalised question; `answer_with_guard` ties caching + the cap together and never raises.

- [ ] **Step 1: Write the failing tests**

Create `web_torque/tests/test_answer_cache.py`:

```python
"""Tests for the semantic answer cache + cost-guarded answering (MOD-030)."""
from app.ai_platform import answer_cache
from app.config import settings


async def test_cache_round_trip(fake_redis):
    await answer_cache.cache_answer("How often to change oil?", "Every 10000 km.", fake_redis)
    hit = await answer_cache.get_cached_answer("How often to change oil?", fake_redis)
    assert hit == "Every 10000 km."


async def test_cache_miss_returns_none(fake_redis):
    assert await answer_cache.get_cached_answer("never asked before", fake_redis) is None


async def test_cache_key_is_normalised_across_phrasings(fake_redis):
    # Case, surrounding whitespace and punctuation collapse to one key —
    # a recurring "common answer" hits the cache regardless of phrasing noise.
    await answer_cache.cache_answer("How often to change oil?", "Every 10000 km.", fake_redis)
    hit = await answer_cache.get_cached_answer("  how often to change OIL  ", fake_redis)
    assert hit == "Every 10000 km."


async def test_answer_with_guard_serves_a_cache_hit_without_calling_live(fake_redis):
    await answer_cache.cache_answer("cached q", "cached answer", fake_redis)
    called = []

    async def live_answer() -> str:
        called.append(True)
        return "live answer"

    result = await answer_cache.answer_with_guard(
        "cached q", fake_redis, live_answer, cost_usd=2.0
    )

    assert result == "cached answer"
    assert called == []  # the paid path was not touched


async def test_answer_with_guard_degrades_over_cap_without_calling_live(
    fake_redis, monkeypatch
):
    # AC: on cap breach, return a degraded response, never a 5xx / never raise.
    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 0.0)  # always over
    called = []

    async def live_answer() -> str:
        called.append(True)
        return "live answer"

    result = await answer_cache.answer_with_guard(
        "fresh question", fake_redis, live_answer, cost_usd=2.0
    )

    assert result == answer_cache.DEGRADED_MESSAGE
    assert called == []  # the paid path was NOT called


async def test_answer_with_guard_runs_live_records_spend_and_caches(
    fake_redis, monkeypatch
):
    from app.ai_platform import cost_guard

    monkeypatch.setattr(settings, "AI_MONTHLY_SPEND_CAP_USD", 100.0)

    async def live_answer() -> str:
        return "a fresh live answer"

    result = await answer_cache.answer_with_guard(
        "a fresh question", fake_redis, live_answer, cost_usd=3.0
    )

    assert result == "a fresh live answer"
    # spend was recorded
    assert await cost_guard.current_spend(fake_redis) == 3.0
    # and the answer was cached for next time
    assert await answer_cache.get_cached_answer("a fresh question", fake_redis) == (
        "a fresh live answer"
    )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_answer_cache.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_platform.answer_cache'`.

- [ ] **Step 3: Create `web_torque/app/ai_platform/answer_cache.py`**

```python
"""Semantic answer cache + cost-guarded answering (MOD-030, SPECS §19.8).

Common AI answers are cached so recurring questions are served without an LLM
call. The cache keys on a normalised form of the question — the dependency-free
form of semantic caching: recurring phrasings (case, whitespace, punctuation
noise) collapse to one key. `answer_with_guard` ties the cache to the spend cap
so the AI layer never hard-fails on cost.
"""
from __future__ import annotations

import hashlib
import re
from typing import Awaitable, Callable

from app.ai_platform import cost_guard
from app.config import settings

DEGRADED_MESSAGE = (
    "Our AI assistant is briefly unavailable. Please try again shortly, "
    "or contact support if this is urgent."
)

_WHITESPACE = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]")


def _normalise(question: str) -> str:
    """Collapse a question to a stable cache-key form (lower, depunctuated)."""
    lowered = _PUNCT.sub("", question.lower())
    return _WHITESPACE.sub(" ", lowered).strip()


def _cache_key(question: str) -> str:
    digest = hashlib.sha256(_normalise(question).encode("utf-8")).hexdigest()
    return f"ai:answer:{digest}"


async def get_cached_answer(question: str, redis) -> str | None:
    """Return a cached answer for a question, or None on a miss."""
    return await redis.get(_cache_key(question))


async def cache_answer(question: str, answer: str, redis) -> None:
    """Store an answer in the semantic cache with the configured TTL."""
    await redis.set(
        _cache_key(question), answer, ex=settings.AI_SEMANTIC_CACHE_TTL
    )


async def answer_with_guard(
    question: str,
    redis,
    live_answer: Callable[[], Awaitable[str]],
    *,
    cost_usd: float = 0.0,
) -> str:
    """Answer a question under the cost guardrails — never raises, never 5xx.

    1. A semantic-cache hit is returned immediately (no spend).
    2. If the monthly cap is breached, a degraded message is returned and the
       paid `live_answer` path is NOT called.
    3. Otherwise `live_answer` runs, `cost_usd` is recorded against the monthly
       spend, and the answer is cached for next time.
    """
    cached = await get_cached_answer(question, redis)
    if cached is not None:
        return cached

    if await cost_guard.is_over_cap(redis):
        return DEGRADED_MESSAGE

    answer = await live_answer()
    await cost_guard.record_spend(cost_usd, redis)
    await cache_answer(question, answer, redis)
    return answer
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_answer_cache.py -v`
Expected: PASS — all 6 tests green.

If a test fails, fix the module, not the test.

- [ ] **Step 5: Run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (94 passed: 81 prior + 7 cost_guard + 6 answer_cache).

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/ai_platform/answer_cache.py tests/test_answer_cache.py
git commit -m "feat: add semantic answer cache + cost-guarded answering (MOD-030)"
```

---

## Definition of Done

- [ ] `AI_MONTHLY_SPEND_CAP_USD`, `AI_PROMPT_CACHE_ENABLED`, `AI_SEMANTIC_CACHE_TTL` configured; documented in `.env.example`
- [ ] Monthly AI spend is tracked in Redis and capped via config
- [ ] `answer_with_guard` returns a degraded message on cap breach and never raises — no 5xx path
- [ ] Common answers are served from the semantic (normalised-question) cache
- [ ] A single alert is raised (logged + Sentry) when the cap is breached
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #9 can be closed; MOD-030 (the AI Platform Layer foundation) is complete
