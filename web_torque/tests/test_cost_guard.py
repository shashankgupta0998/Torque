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
