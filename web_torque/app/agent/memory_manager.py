"""
Memory manager — MOD-023B (TASK-V1.1-017)

Loads and saves cross-session memory summaries for a customer.
Agent spec §4: Memory is permanent — never deleted.

RULE-V1.1-006: customer_memory rows accumulate forever.
"""
import logging
from typing import Any

from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat import CustomerMemory

logger = logging.getLogger(__name__)


async def load_memories(
    db: AsyncSession,
    customer_id: int,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Load all memory summaries for a customer, newest first.

    Returns list of summary dicts for injection into the LLM system prompt.
    """
    query = (
        select(CustomerMemory)
        .where(CustomerMemory.customer_id == customer_id)
        .order_by(desc(CustomerMemory.created_at))
    )
    if limit:
        query = query.limit(limit)

    result = await db.execute(query)
    memories = list(result.scalars().all())

    summaries = [m.summary for m in memories]

    logger.info(
        "Loaded %d memory summaries for customer #%d",
        len(summaries), customer_id,
    )
    return summaries


async def save_memory(
    db: AsyncSession,
    customer_id: int,
    session_id: str,
    summary: dict[str, Any],
) -> CustomerMemory:
    """
    Save a new memory summary for a completed session.
    Idempotent: checks if summary already exists for this session_id.
    """
    # Check for existing summary for this session
    existing = await db.execute(
        select(CustomerMemory).where(
            CustomerMemory.session_id == session_id,
            CustomerMemory.customer_id == customer_id,
        )
    )
    if existing.scalar_one_or_none():
        logger.info(
            "Memory summary already exists for session %s, skipping",
            session_id,
        )
        return existing.scalar_one()

    memory = CustomerMemory(
        customer_id=customer_id,
        session_id=session_id,
        summary=summary,
    )
    db.add(memory)
    await db.flush()
    await db.refresh(memory)

    logger.info(
        "Saved memory summary for customer #%d session %s",
        customer_id, session_id,
    )
    return memory


def format_memories_for_prompt(summaries: list[dict]) -> str:
    """
    Format memory summaries for inclusion in the LLM system prompt.
    Agent spec §9: Injected as "What you know about this customer from past conversations".
    """
    if not summaries:
        return "No previous conversations with this customer."

    lines = []
    for i, s in enumerate(summaries, 1):
        parts = []

        vehicles = s.get("vehicle_mentions", [])
        if vehicles:
            parts.append(f"Vehicles discussed: {', '.join(vehicles)}")

        topics = s.get("topics_discussed", [])
        if topics:
            parts.append(f"Topics: {', '.join(topics)}")

        decisions = s.get("decisions_reached", [])
        if decisions:
            parts.append(f"Decisions: {', '.join(decisions)}")

        questions = s.get("open_questions", [])
        if questions:
            parts.append(f"Open questions: {', '.join(questions)}")

        last_date = s.get("last_discussed_at", "unknown date")
        parts.append(f"Date: {last_date}")

        lines.append(f"Session {i}: " + " | ".join(parts))

    return "\n".join(lines)
