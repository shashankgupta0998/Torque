"""
Agent background jobs — MOD-023B (TASK-V1.1-019)

Celery tasks for post-session processing:
  - summarise_session: LLM-powered conversation summarisation → customer_memory

RULE-V1.1-006: Memory summaries are NEVER deleted.
"""
from __future__ import annotations

import json
import logging

from app.jobs.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.jobs.agent_jobs.summarise_session",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def summarise_session(self, session_id: str, customer_id: int) -> dict:
    """
    Summarise a completed chat session and store as customer memory.

    Called when a session is ended (agent_service.end_session).
    Pipeline:
      1. Load session messages from DB
      2. Build summarisation prompt
      3. Call LLM for structured summary
      4. Store summary in customer_memory table

    The summary JSON schema:
    {
        "vehicle_mentions": ["Maruti Swift 2022", ...],
        "topics_discussed": ["oil change interval", ...],
        "decisions_reached": ["customer will book oil change next week"],
        "open_questions": ["knocking noise not yet diagnosed"],
        "last_discussed_at": "2024-01-15T10:30:00Z"
    }
    """
    import asyncio

    loop = asyncio.new_event_loop()
    try:
        result = loop.run_until_complete(
            _async_summarise(session_id, customer_id)
        )
        return result
    except Exception as exc:
        logger.error(
            "summarise_session failed for session %s: %s",
            session_id,
            str(exc),
        )
        raise self.retry(exc=exc)
    finally:
        loop.close()


async def _async_summarise(session_id: str, customer_id: int) -> dict:
    """Async implementation of session summarisation."""
    from sqlalchemy import select

    from app.core.database import async_engine
    from app.config import settings
    from app.models.chat import ChatSession, CustomerMemory
    from app.agent.memory_manager import save_memory

    from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession
    from sqlalchemy.ext.asyncio import async_sessionmaker

    async_session = async_sessionmaker(async_engine, class_=_AsyncSession)

    async with async_session() as db:
        # 1. Load session
        result = await db.execute(
            select(ChatSession).where(ChatSession.id == session_id)
        )
        session = result.scalar_one_or_none()

        if session is None:
            logger.warning("Session %s not found for summarisation", session_id)
            return {"status": "skipped", "reason": "session_not_found"}

        if not session.messages:
            logger.info("Session %s has no messages, skipping summarisation", session_id)
            session.status = "summarised"
            await db.commit()
            return {"status": "skipped", "reason": "no_messages"}

        # 2. Build summarisation prompt
        messages_text = _format_messages_for_summary(session.messages)

        # 3. Get summary (LLM or mock)
        summary = await _get_summary(messages_text, settings.ANTHROPIC_API_KEY)

        # 4. Store in customer_memory
        await save_memory(db, customer_id, session_id, summary)

        # 5. Update session status
        session.status = "summarised"
        await db.commit()

        logger.info(
            "Summarised session %s for customer #%d: %d topics",
            session_id,
            customer_id,
            len(summary.get("topics_discussed", [])),
        )

        return {
            "status": "success",
            "session_id": session_id,
            "topics_count": len(summary.get("topics_discussed", [])),
        }


def _format_messages_for_summary(messages: list[dict]) -> str:
    """Format session messages into a readable transcript for the LLM."""
    lines = []
    for msg in messages:
        role = msg.get("role", "unknown").capitalize()
        content = msg.get("content", "")
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


async def _get_summary(messages_text: str, api_key: str | None) -> dict:
    """Get a structured summary of the conversation."""
    if not api_key:
        return _mock_summary(messages_text)

    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=api_key)

        prompt = f"""Analyse this vehicle maintenance support conversation and produce a JSON summary.

The JSON must contain exactly these keys:
- "vehicle_mentions": list of vehicles discussed (e.g., ["Maruti Swift 2022"])
- "topics_discussed": list of main topics (e.g., ["oil change interval", "engine noise"])
- "decisions_reached": list of any decisions or conclusions
- "open_questions": list of unresolved questions or issues
- "last_discussed_at": ISO 8601 timestamp of the conversation

Conversation transcript:
{messages_text}

Respond ONLY with the JSON object, no other text."""

        response = await client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )

        raw_text = response.content[0].text.strip()

        # Parse JSON from response
        # Handle potential markdown code blocks
        if raw_text.startswith("```"):
            raw_text = raw_text.split("\n", 1)[1]
            if raw_text.endswith("```"):
                raw_text = raw_text[:-3].strip()

        summary = json.loads(raw_text)
        return summary

    except Exception as e:
        logger.error("LLM summarisation failed: %s", str(e))
        return _mock_summary(messages_text)


def _mock_summary(messages_text: str) -> dict:
    """Generate a mock summary for dev mode (no API key)."""
    from datetime import datetime, timezone

    # Simple keyword extraction for mock
    text_lower = messages_text.lower()

    topics = []
    if any(w in text_lower for w in ["oil", "change"]):
        topics.append("oil change")
    if any(w in text_lower for w in ["noise", "sound", "knocking"]):
        topics.append("engine noise diagnosis")
    if any(w in text_lower for w in ["service", "interval"]):
        topics.append("service intervals")
    if any(w in text_lower for w in ["warning", "light"]):
        topics.append("warning light identification")
    if not topics:
        topics.append("general vehicle enquiry")

    return {
        "vehicle_mentions": [],
        "topics_discussed": topics,
        "decisions_reached": [],
        "open_questions": [],
        "last_discussed_at": datetime.now(timezone.utc).isoformat(),
    }
