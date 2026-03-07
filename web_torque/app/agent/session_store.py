"""
Session store — MOD-023B (TASK-V1.1-017)

Redis-backed session message store for the current chat session.
Agent spec §4.1: Last 20 messages kept in active context.

RULE-V1.1-005: Redis session store = current session only, expires 1hr.
              customer_memory table = cross-session summaries, permanent.
              These are two separate systems.
"""
import json
import logging
from datetime import datetime, timezone
from typing import Any

import redis.asyncio as aioredis

from app.config import settings

logger = logging.getLogger(__name__)

_redis: aioredis.Redis | None = None

MAX_MESSAGES = settings.CHATBOT_MAX_HISTORY_MESSAGES  # 20
SESSION_TTL = settings.CHATBOT_SESSION_TTL  # 3600 seconds (1 hour)


def _session_key(session_id: str) -> str:
    """Redis key for a session's message list."""
    return f"agent:session:{session_id}:messages"


async def _get_redis() -> aioredis.Redis:
    """Get or create Redis connection."""
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


async def get_messages(session_id: str) -> list[dict[str, Any]]:
    """
    Get all messages for a session from Redis.
    Returns up to MAX_MESSAGES most recent messages.
    """
    r = await _get_redis()
    key = _session_key(session_id)

    raw = await r.get(key)
    if not raw:
        return []

    try:
        messages = json.loads(raw)
        # Return last N messages only
        return messages[-MAX_MESSAGES:]
    except json.JSONDecodeError:
        return []


async def add_message(
    session_id: str,
    role: str,
    content: str,
    *,
    card: dict | None = None,
    quick_replies: list | None = None,
) -> None:
    """
    Add a message to the session store.
    Automatically trims to MAX_MESSAGES and refreshes TTL.
    """
    r = await _get_redis()
    key = _session_key(session_id)

    message = {
        "role": role,
        "content": content,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    if card:
        message["card"] = card
    if quick_replies:
        message["quick_replies"] = quick_replies

    # Get existing messages
    raw = await r.get(key)
    messages = json.loads(raw) if raw else []

    # Append and trim
    messages.append(message)
    messages = messages[-MAX_MESSAGES:]

    # Store with TTL refresh
    await r.set(key, json.dumps(messages, default=str), ex=SESSION_TTL)


async def clear_session(session_id: str) -> None:
    """Delete all messages for a session from Redis."""
    r = await _get_redis()
    await r.delete(_session_key(session_id))


async def refresh_ttl(session_id: str) -> None:
    """Refresh the TTL for a session (on activity)."""
    r = await _get_redis()
    await r.expire(_session_key(session_id), SESSION_TTL)
