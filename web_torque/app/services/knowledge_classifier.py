"""Knowledge pre-classifier (MOD-029, ARCH-028).

Proposes a claim_type, a trust_tier and marketing flags for a scraped item.
Keyword rules first; an injected LLM classifier may override. Never raises —
a classifier failure falls back to the rule proposal so the ingestion gate
always has something for the expert to review.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

_CLAIM_TYPES = ("spec", "reliability", "cost", "subjective", "marketing")
_TRUST_TIERS = ("gold", "high", "baseline", "low")

# phrases that signal marketing / sponsored copy
_MARKETING_MARKERS = (
    "buy now", "best deal", "limited time", "limited offer", "sponsored",
    "act now", "don't miss", "exclusive offer", "% off", "lowest price",
    "best ever", "number one", "★",
)


@dataclass
class ClassifierProposal:
    """A proposed classification for a knowledge item."""

    claim_type: str
    trust_tier: str
    flags: list[str] = field(default_factory=list)


def _classify_by_rules(content: str) -> ClassifierProposal:
    """Keyword-rule proposal. Marketing copy is flagged and tiered low."""
    lowered = content.lower()
    if any(marker in lowered for marker in _MARKETING_MARKERS):
        return ClassifierProposal(
            claim_type="marketing", trust_tier="low", flags=["marketing_language"]
        )
    # neutral default — an expert sets the real tier
    return ClassifierProposal(claim_type="subjective", trust_tier="baseline", flags=[])


async def classify(
    content: str,
    *,
    llm_classify: Callable[[str], Awaitable[dict]] | None = None,
) -> ClassifierProposal:
    """Classify a knowledge item. Rules first; an injected LLM may override.

    `llm_classify` is expected to run on the cheap model tier
    (model_router.resolve("cheap")). If it raises or returns an invalid
    proposal, the rule-based proposal stands. This function never raises.
    """
    rule_proposal = _classify_by_rules(content)

    if llm_classify is None:
        return rule_proposal

    try:
        guess = await llm_classify(content)
    except Exception:
        return rule_proposal

    claim_type = guess.get("claim_type")
    trust_tier = guess.get("trust_tier")
    if claim_type in _CLAIM_TYPES and trust_tier in _TRUST_TIERS:
        flags = guess.get("flags") or []
        return ClassifierProposal(
            claim_type=claim_type, trust_tier=trust_tier, flags=list(flags)
        )
    return rule_proposal
