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
