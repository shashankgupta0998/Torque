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
