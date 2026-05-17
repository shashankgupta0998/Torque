# MOD-030 — Config-Driven Model Routing Layer — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the config-driven model-routing layer so AI feature code requests a model *tier* (`cheap` / `mid` / `frontier`) rather than a hardcoded model id.

**Architecture:** Per SPECS §19.8 and ARCH-025, model selection goes through `app/ai_platform/model_router.py`. The tier→model map is environment config (three `AI_MODEL_TIER_*` settings on `app/config.py`), swappable with no code change. The router exposes `resolve(tier) -> model_id` and a `health_check(probe)` that runs a trivial call through every tier. The actual LLM-invoking call is *injected* into `health_check` as a `probe` callable — this keeps the routing layer decoupled from any specific LLM SDK (no LLM client is chosen or added in this issue; a later MOD-030 issue wires a real probe). This is the first module of the v1.2 AI Platform Layer; `app/ai_platform/` does not exist yet.

**Tech Stack:** Python 3.12, pydantic-settings, pytest.

**Covers:** GitHub issue #6 (MOD-030: Config-driven model routing layer). Acceptance criteria: a tier resolver returns a model from env config for cheap/mid/frontier; no model id hardcoded in feature code; a health check performs a trivial call through each tier; swapping the tier→model config needs no code change.

**Scope note:** Only the routing layer. The orchestrator (#8), context store (#7), and cost guardrails (#9) are separate MOD-030 issues. No real LLM client is added here.

---

### Task 1: AI model-tier configuration settings

**Files:**
- Modify: `web_torque/app/config.py`
- Modify: `web_torque/.env.example`

Three env-var settings hold the tier→model map. Defaults are empty strings (a real deployment fills them in `.env`).

- [ ] **Step 1: Add the settings to `Settings`**

In `web_torque/app/config.py`, inside the `Settings` class, after the `CHATBOT_SESSION_TTL` line (the last setting before `model_config`), add:

```python
    # ── AI Platform — model routing (MOD-030, ARCH-025, SPECS §19.8) ──
    # tier→model map. Empty = unconfigured. During development all three
    # may point at one free model; swapped to paid models before launch.
    AI_MODEL_TIER_CHEAP: str = ""     # buddy agent, intent routing, data extraction
    AI_MODEL_TIER_MID: str = ""       # standard chatbot answers
    AI_MODEL_TIER_FRONTIER: str = ""  # complex maintenance explanation, review synthesis
```

- [ ] **Step 2: Document the settings in `.env.example`**

Append to `web_torque/.env.example`:

```
# ── AI Platform — model routing (MOD-030) ────────────────────────────
# tier→model map. In dev, all three may point at one free model.
AI_MODEL_TIER_CHEAP=
AI_MODEL_TIER_MID=
AI_MODEL_TIER_FRONTIER=
```

- [ ] **Step 3: Verify config imports cleanly**

Run: `cd web_torque && python3 -c "from app.config import settings; print(settings.AI_MODEL_TIER_CHEAP == '' and settings.AI_MODEL_TIER_MID == '' and settings.AI_MODEL_TIER_FRONTIER == '')"`
Expected: prints `True`.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/config.py .env.example
git commit -m "feat: add AI model-tier configuration settings"
```

---

### Task 2: The `model_router` module

**Files:**
- Create: `web_torque/app/ai_platform/__init__.py`
- Create: `web_torque/app/ai_platform/model_router.py`
- Create: `web_torque/tests/test_model_router.py`

`resolve(tier)` maps a tier name to its configured model id. `health_check(probe)` runs a trivial call through every tier. TDD: tests first.

- [ ] **Step 1: Create the package marker**

Create `web_torque/app/ai_platform/__init__.py` as an empty file (0 bytes) — it marks `ai_platform` as a Python package.

- [ ] **Step 2: Write the failing tests**

Create `web_torque/tests/test_model_router.py`:

```python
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
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_model_router.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_platform.model_router'`.

- [ ] **Step 4: Create `web_torque/app/ai_platform/model_router.py`**

```python
"""Config-driven model routing (MOD-030, ARCH-025, SPECS §19.8).

Feature code requests a model TIER — "cheap", "mid", or "frontier" — never a
model id. The tier→model map is environment config (Settings.AI_MODEL_TIER_*),
swappable with no code change. During development all tiers may point at one
free model; they are swapped to paid models before the pilot launch.
"""
from __future__ import annotations

from typing import Awaitable, Callable, Literal

from app.config import settings

Tier = Literal["cheap", "mid", "frontier"]

# Every tier, in ascending capability order.
TIERS: tuple[Tier, ...] = ("cheap", "mid", "frontier")

# tier name → the Settings attribute holding its model id.
_TIER_SETTING: dict[str, str] = {
    "cheap": "AI_MODEL_TIER_CHEAP",
    "mid": "AI_MODEL_TIER_MID",
    "frontier": "AI_MODEL_TIER_FRONTIER",
}


def resolve(tier: str) -> str:
    """Return the configured model id for a tier.

    Raises:
        ValueError: the tier name is not one of cheap/mid/frontier, or the
            tier has no model configured (an unconfigured tier is a deployment
            error and is surfaced loudly rather than defaulting silently).
    """
    setting_name = _TIER_SETTING.get(tier)
    if setting_name is None:
        raise ValueError(
            f"Unknown model tier {tier!r}; expected one of {', '.join(TIERS)}"
        )
    model = getattr(settings, setting_name)
    if not model:
        raise ValueError(
            f"Model tier {tier!r} is not configured — "
            f"set {setting_name} in the environment"
        )
    return model


async def health_check(
    probe: Callable[[str], Awaitable[bool]],
) -> dict[str, bool]:
    """Run a trivial call through every tier and report per-tier health.

    `probe` is the actual model-invoking call, injected so the routing layer
    stays decoupled from any specific LLM client. It receives a resolved model
    id and returns True on a successful trivial call. A tier is reported
    unhealthy if it fails to resolve, or if `probe` raises or returns False.
    """
    results: dict[str, bool] = {}
    for tier in TIERS:
        try:
            model = resolve(tier)
            results[tier] = bool(await probe(model))
        except Exception:
            results[tier] = False
    return results
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_model_router.py -v`
Expected: PASS — all 7 tests green.

If a test fails, investigate — fix the module, not the test. The async tests rely on `pytest-asyncio` (already configured for the suite, as the existing `tests/test_cancellation_service.py` async tests show).

- [ ] **Step 6: Run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (63 passed: 56 prior + 7 new).

- [ ] **Step 7: Commit**

```bash
cd web_torque && git add app/ai_platform/__init__.py app/ai_platform/model_router.py tests/test_model_router.py
git commit -m "feat: add config-driven model routing layer (MOD-030)"
```

---

## Definition of Done

- [ ] `Settings` has `AI_MODEL_TIER_CHEAP` / `MID` / `FRONTIER`; documented in `.env.example`
- [ ] `app/ai_platform/model_router.py` exists with `resolve(tier)` and `health_check(probe)`
- [ ] `resolve` returns the configured model per tier and raises `ValueError` for an unknown or unconfigured tier
- [ ] `health_check` runs a trivial call through every tier and reports per-tier health
- [ ] No model id is hardcoded — the tier→model map is entirely config-driven; swapping it needs no code change (AC-AIPLAT-004)
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #6 can be closed
