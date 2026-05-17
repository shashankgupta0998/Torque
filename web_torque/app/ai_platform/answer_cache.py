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
