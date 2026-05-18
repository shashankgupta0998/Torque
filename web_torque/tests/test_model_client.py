"""Tests for the model_client seam (architecture refactor — Candidate 2)."""
import pytest

from app.config import settings
from app.ai_platform import model_client


async def test_with_fallback_skips_work_when_no_model_configured(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    called = False

    async def work():
        nonlocal called
        called = True
        return "model"

    result = await model_client.with_fallback(work, lambda: "fallback")
    assert result == "fallback"
    assert called is False


async def test_with_fallback_returns_work_result_when_model_configured(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test-key")

    async def work():
        return "model"

    result = await model_client.with_fallback(work, lambda: "fallback")
    assert result == "model"


async def test_with_fallback_degrades_when_work_raises(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test-key")

    async def work():
        raise RuntimeError("model exploded")

    result = await model_client.with_fallback(work, lambda: "fallback")
    assert result == "fallback"


async def test_with_fallback_uses_on_error_for_runtime_failures(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test-key")

    async def work():
        raise RuntimeError("model exploded")

    result = await model_client.with_fallback(
        work, lambda: "missing", on_error=lambda: "errored"
    )
    assert result == "errored"
