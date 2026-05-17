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
