"""Tests for the config-driven model router (MOD-030, ARCH-025, SPECS §19.8)."""
import pytest

from app.config import settings
from app.ai_platform import model_router


@pytest.fixture
def configured_tiers(monkeypatch):
    """Point the three tiers at distinct model ids for the duration of a test."""
    monkeypatch.setattr(settings, "AI_MODEL_TIER_CHEAP", "model-cheap-1")
    monkeypatch.setattr(settings, "AI_MODEL_TIER_MID", "model-mid-1")
    monkeypatch.setattr(settings, "AI_MODEL_TIER_FRONTIER", "model-frontier-1")


def test_resolve_returns_configured_model_per_tier(configured_tiers):
    assert model_router.resolve("cheap") == "model-cheap-1"
    assert model_router.resolve("mid") == "model-mid-1"
    assert model_router.resolve("frontier") == "model-frontier-1"


def test_resolve_rejects_unknown_tier(configured_tiers):
    with pytest.raises(ValueError):
        model_router.resolve("ultra")


def test_resolve_rejects_unconfigured_tier(monkeypatch):
    # An empty tier setting is a deployment error — surfaced loudly, not silently.
    monkeypatch.setattr(settings, "AI_MODEL_TIER_CHEAP", "")
    with pytest.raises(ValueError):
        model_router.resolve("cheap")


def test_swapping_config_changes_resolution_with_no_code_change(monkeypatch):
    # AC-AIPLAT-004: swapping the tier→model config needs no code change.
    monkeypatch.setattr(settings, "AI_MODEL_TIER_MID", "first-model")
    assert model_router.resolve("mid") == "first-model"
    monkeypatch.setattr(settings, "AI_MODEL_TIER_MID", "second-model")
    assert model_router.resolve("mid") == "second-model"


async def test_health_check_reports_all_tiers_healthy(configured_tiers):
    seen: list[str] = []

    async def probe(model_id: str) -> bool:
        seen.append(model_id)
        return True

    result = await model_router.health_check(probe)

    assert result == {"cheap": True, "mid": True, "frontier": True}
    # the trivial call went through each tier's resolved model
    assert set(seen) == {"model-cheap-1", "model-mid-1", "model-frontier-1"}


async def test_health_check_marks_a_tier_unhealthy_when_probe_fails(configured_tiers):
    async def probe(model_id: str) -> bool:
        if model_id == "model-mid-1":
            raise RuntimeError("model unreachable")
        return True

    result = await model_router.health_check(probe)

    assert result == {"cheap": True, "mid": False, "frontier": True}


async def test_health_check_marks_unconfigured_tier_unhealthy(monkeypatch):
    monkeypatch.setattr(settings, "AI_MODEL_TIER_CHEAP", "model-cheap-1")
    monkeypatch.setattr(settings, "AI_MODEL_TIER_MID", "")  # unconfigured
    monkeypatch.setattr(settings, "AI_MODEL_TIER_FRONTIER", "model-frontier-1")

    async def probe(model_id: str) -> bool:
        return True

    result = await model_router.health_check(probe)

    assert result["mid"] is False
    assert result["cheap"] is True
    assert result["frontier"] is True
