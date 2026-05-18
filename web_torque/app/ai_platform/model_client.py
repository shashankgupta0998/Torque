"""The model-call seam — one home for "call the model, or degrade gracefully".

Every AI feature delegates its model call here so the client lifecycle and
the graceful-degradation contract live in exactly one place:

  - `complete` is the raw call — a cached `AsyncAnthropic` client plus the
    `.content[0].text` extraction. It raises on error.
  - `with_fallback` runs a model-dependent operation, returning a deterministic
    fallback when no model is configured or the call fails.

AI features must never hard-fail — degrade to a template/cached answer
instead (ARCH-025, SPECS §17.10). `model_router` decides *which* model;
this module *calls* it.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable, TypeVar

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

_client = None


def _anthropic_client():
    """Lazily build and cache the AsyncAnthropic client.

    Only ever reached from inside `with_fallback`, which has already
    confirmed a key is configured.
    """
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    return _client


async def complete(
    *,
    model: str,
    messages: list[dict],
    max_tokens: int,
    system: str | list[dict] | None = None,
) -> str:
    """Run one model completion and return its text. Raises on any failure.

    Intended to be called from inside a `with_fallback` `work` callable, which
    owns the error handling and the no-model-configured short-circuit.
    """
    kwargs: dict = {"model": model, "max_tokens": max_tokens, "messages": messages}
    if system is not None:
        kwargs["system"] = system
    response = await _anthropic_client().messages.create(**kwargs)
    return response.content[0].text


async def with_fallback(
    work: Callable[[], Awaitable[T]],
    fallback: Callable[[], T],
    *,
    on_error: Callable[[], T] | None = None,
) -> T:
    """Run a model-dependent operation, degrading gracefully.

    `work` is the whole model-dependent operation — the `complete` call plus
    any response parsing. When no model is configured `work` is skipped and
    `fallback()` is returned. When `work` raises, `on_error()` is returned if
    given, otherwise `fallback()`. AI features never hard-fail (ARCH-025).
    """
    if not settings.ANTHROPIC_API_KEY:
        return fallback()
    try:
        return await work()
    except Exception as exc:  # never hard-fail — degrade to the fallback
        logger.warning("LLM call failed (%s); using fallback", exc)
        return (on_error or fallback)()
