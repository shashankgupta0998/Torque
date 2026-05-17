"""Agent orchestrator — routes each interaction to exactly ONE specialist
(MOD-030, ARCH-022, SPECS §19.8).

The orchestrator is a routing decision, never an agent-to-agent conversation:
it classifies intent and dispatches to one specialist handler. Routing is
lightweight — keyword rules first, a cheap-tier LLM classifier only when the
rules are ambiguous, and the maintenance chatbot as the safe default so an
unclassifiable interaction never errors.
"""
from __future__ import annotations

from typing import Awaitable, Callable, Literal

Specialist = Literal["ai_search", "chatbot", "buddy"]

SPECIALISTS: tuple[Specialist, ...] = ("ai_search", "chatbot", "buddy")

# Safe default — an unclassifiable interaction always has somewhere to go.
DEFAULT_SPECIALIST: Specialist = "chatbot"

# Keyword rules: a specialist and the phrases that signal its intent.
_RULES: tuple[tuple[Specialist, tuple[str, ...]], ...] = (
    (
        "ai_search",
        (
            "find a garage", "search for", "near me",
            "looking for a garage", "book a service", "which garage",
        ),
    ),
    (
        "buddy",
        (
            "just checking in", "how is my car", "how's my car",
            "monthly check", "you asked me to",
        ),
    ),
)


def classify_by_rules(text: str) -> Specialist | None:
    """Lightweight keyword routing.

    Returns a specialist when exactly one rule group matches; None when
    nothing matches or two groups match (ambiguous).
    """
    lowered = text.lower()
    matched = {
        specialist
        for specialist, keywords in _RULES
        if any(kw in lowered for kw in keywords)
    }
    if len(matched) == 1:
        return next(iter(matched))
    return None


async def classify(
    text: str,
    *,
    cheap_classifier: Callable[[str], Awaitable[str | None]] | None = None,
) -> Specialist:
    """Classify an interaction's intent to exactly one specialist.

    Rules first. Only when the rules are ambiguous is `cheap_classifier`
    consulted — it is expected to run on the cheap model tier
    (model_router.resolve("cheap")). If everything is inconclusive, or the
    classifier raises or returns an unknown value, the maintenance chatbot is
    the safe default. This function never raises.
    """
    by_rules = classify_by_rules(text)
    if by_rules is not None:
        return by_rules

    if cheap_classifier is not None:
        try:
            guess = await cheap_classifier(text)
        except Exception:
            guess = None
        if guess in SPECIALISTS:
            return guess  # type: ignore[return-value]

    return DEFAULT_SPECIALIST


async def dispatch(
    text: str,
    registry: dict[str, Callable[[str], Awaitable[object]]],
    *,
    cheap_classifier: Callable[[str], Awaitable[str | None]] | None = None,
) -> object:
    """Route an interaction to exactly ONE specialist handler; return its result.

    `registry` maps specialist name → an async handler. It must contain the
    default specialist (chatbot). If the classified specialist has no handler
    registered yet — initially only the chatbot is wired — the interaction
    falls back to the chatbot handler. The orchestrator dispatches exactly
    once; specialists never call each other (ARCH-022).
    """
    specialist = await classify(text, cheap_classifier=cheap_classifier)
    handler = registry.get(specialist) or registry.get(DEFAULT_SPECIALIST)
    if handler is None:
        raise ValueError(
            f"orchestrator registry must contain the default specialist "
            f"{DEFAULT_SPECIALIST!r}"
        )
    return await handler(text)
