"""Model-facing callables for the buddy engine — MOD-028 (ARCH-025).

`extract` and `compose` are the two operations the conversation engine
delegates to a model. They run on the cheap model tier with the persona as a
cacheable prompt block; when no model is configured they fall back to
deterministic templates so the engine still runs in dev and tests.
"""
from __future__ import annotations

import json
import logging

from app.ai_platform import model_router
from app.buddy.conversation import BUDDY_PERSONA, BuddyField
from app.config import settings

logger = logging.getLogger(__name__)


def _template_extract(message: str, field: BuddyField) -> str | None:
    """Deterministic value extraction — the no-model fallback.

    For a closed value set, returns the first allowed value whose keywords
    appear in the message; for free text, the trimmed message.
    """
    lowered = message.lower()
    if field.allowed is None:
        trimmed = message.strip()
        return trimmed[:300] if trimmed else None
    for value in field.allowed:
        if any(word in lowered for word in value.split("_")):
            return value
    return None


async def extract(message: str, field: BuddyField) -> str | None:
    """Extract the value of `field` from a customer reply."""
    if not settings.ANTHROPIC_API_KEY:
        return _template_extract(message, field)
    try:
        return await _model_extract(message, field)
    except Exception as exc:  # never hard-fail — fall back to the template
        logger.warning("Buddy extract model call failed (%s)", exc)
        return _template_extract(message, field)


async def compose(field: BuddyField, gathered: dict[str, str]) -> str:
    """Compose the next warm question for `field`."""
    if not settings.ANTHROPIC_API_KEY:
        return field.question_hint
    try:
        return await _model_compose(field, gathered)
    except Exception as exc:
        logger.warning("Buddy compose model call failed (%s)", exc)
        return field.question_hint


def _client_and_model():
    import anthropic

    return (
        anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY),
        model_router.resolve("cheap"),
    )


def _system_block() -> list[dict]:
    """The persona as a cacheable system block (prompt caching, ARCH-025)."""
    block: dict = {"type": "text", "text": BUDDY_PERSONA}
    if settings.AI_PROMPT_CACHE_ENABLED:
        block["cache_control"] = {"type": "ephemeral"}
    return [block]


async def _model_extract(message: str, field: BuddyField) -> str | None:
    client, model = _client_and_model()
    allowed = (
        f" Respond with exactly one of: {', '.join(field.allowed)}."
        if field.allowed
        else " Respond with a short phrase, or NONE if the reply says nothing."
    )
    response = await client.messages.create(
        model=model,
        max_tokens=32,
        system=_system_block(),
        messages=[{
            "role": "user",
            "content": (
                f"The customer was asked about '{field.name}'. Their reply: "
                f"\"{message}\". Extract the value.{allowed}"
            ),
        }],
    )
    answer = response.content[0].text.strip()
    if answer.upper() == "NONE" or not answer:
        return None
    if field.allowed and answer not in field.allowed:
        return _template_extract(message, field)
    return answer


async def _model_compose(field: BuddyField, gathered: dict[str, str]) -> str:
    client, model = _client_and_model()
    response = await client.messages.create(
        model=model,
        max_tokens=128,
        system=_system_block(),
        messages=[{
            "role": "user",
            "content": (
                f"Ask the customer this, warmly and briefly: "
                f"{field.question_hint}\n"
                f"(Context already gathered: {json.dumps(gathered)})"
            ),
        }],
    )
    return response.content[0].text.strip()
