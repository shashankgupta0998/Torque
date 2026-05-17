"""
Agent service — MOD-023B (TASK-V1.1-017)

Orchestrates the full pipeline for each incoming message:
  1. Load/create session
  2. Load customer memories
  3. Resolve vehicle document
  4. Fetch booking history
  5. Build context
  6. Call LLM
  7. Parse response
  8. Store messages
  9. Return structured response

Agent spec §6.1: System diagram.
"""
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from dataclasses import asdict

from app.agent import (
    booking_history_fetcher,
    context_builder,
    knowledge_citation,
    memory_manager,
    response_parser,
    session_store,
    vehicle_doc_resolver,
)
from app.config import settings
from app.models.chat import ChatSession
from app.models.vehicle import Vehicle

logger = logging.getLogger(__name__)


async def handle_message(
    db: AsyncSession,
    customer_id: int,
    message: str,
    *,
    session_id: str | None = None,
    vehicle_id: int | None = None,
) -> dict:
    """
    Process a customer message and return the agent's response.

    Args:
        customer_id: Authenticated customer user ID
        message: Customer's message text
        session_id: Existing session ID (None for first message)
        vehicle_id: Optional vehicle context

    Returns:
        {
            "session_id": str,
            "reply": str,
            "card": dict | None,
            "quick_replies": list | None,
            "is_streaming": False,
        }
    """
    # ── 1. Load or create session ────────────────────────────────────
    session = None
    if session_id:
        session = await _get_session(db, session_id, customer_id)

    if session is None:
        session = await _create_session(db, customer_id, vehicle_id)
        session_id = session.id

    # Update last_active_at
    session.last_active_at = datetime.now(timezone.utc)
    await db.flush()

    # ── 2. Resolve vehicle context ───────────────────────────────────
    vehicle_context = session.vehicle_context
    make, model, year = None, None, None

    if vehicle_id or session.vehicle_id:
        vid = vehicle_id or session.vehicle_id
        vehicle = await _get_vehicle(db, vid)
        if vehicle:
            make = vehicle.make
            model = vehicle.model_name
            year = vehicle.year
            vehicle_context = f"{make} {model} {year}"
            # Update session context if not set
            if not session.vehicle_context:
                session.vehicle_context = vehicle_context
                session.vehicle_id = vid
                await db.flush()

    # ── 3. Load memory summaries ─────────────────────────────────────
    memories = await memory_manager.load_memories(db, customer_id)

    # ── 4. Resolve vehicle document ──────────────────────────────────
    doc_resolution = None
    vehicle_document = None
    vehicle_caveat = None

    if make and model:
        doc_resolution = await vehicle_doc_resolver.resolve(db, make, model, year)
        vehicle_document = doc_resolution.content
        vehicle_caveat = doc_resolution.caveat_message

    # ── 5. Fetch booking history ─────────────────────────────────────
    booking_history = await booking_history_fetcher.get_customer_history(
        db, customer_id, vehicle_id=vehicle_id or session.vehicle_id
    )

    # ── 6. Get session messages from Redis ───────────────────────────
    session_messages = await session_store.get_messages(session_id)

    # ── 6b. Select trust-tiered knowledge citations (ARCH-026) ───────
    citations = await knowledge_citation.select_citations(
        db, make=make, query=message
    )

    # ── 7. Build LLM context ────────────────────────────────────────
    messages = context_builder.build_messages(
        memory_summaries=memories,
        vehicle_document=vehicle_document,
        vehicle_caveat=vehicle_caveat,
        booking_history=booking_history,
        session_messages=session_messages,
        current_message=message,
        vehicle_context=vehicle_context,
        citations=citations,
    )

    # ── 8. Call LLM ─────────────────────────────────────────────────
    raw_response = await _call_llm(messages)

    # ── 9. Parse response ───────────────────────────────────────────
    parsed = response_parser.parse_response(raw_response)

    # ── 10. Store messages in Redis ──────────────────────────────────
    await session_store.add_message(session_id, "user", message)
    await session_store.add_message(
        session_id,
        "assistant",
        parsed["reply"],
        card=parsed["card"],
        quick_replies=parsed["quick_replies"],
    )

    # ── 11. Also persist to session messages JSONB ───────────────────
    now_iso = datetime.now(timezone.utc).isoformat()
    new_messages = list(session.messages or [])
    new_messages.append({"role": "user", "content": message, "ts": now_iso})
    new_messages.append({
        "role": "assistant",
        "content": parsed["reply"],
        "card": parsed["card"],
        "quick_replies": parsed["quick_replies"],
        "ts": now_iso,
    })
    session.messages = new_messages
    await db.flush()

    return {
        "session_id": session_id,
        "reply": parsed["reply"],
        "card": parsed["card"],
        "quick_replies": parsed["quick_replies"],
        "citations": [asdict(c) for c in citations],
        "is_streaming": False,
    }


async def get_session(
    db: AsyncSession,
    session_id: str,
    customer_id: int,
) -> dict | None:
    """Get session data for the customer (AC-AGENT-012: own sessions only)."""
    session = await _get_session(db, session_id, customer_id)
    if session is None:
        return None

    return {
        "session_id": session.id,
        "vehicle_context": session.vehicle_context,
        "messages": session.messages or [],
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "status": session.status,
    }


async def end_session(
    db: AsyncSession,
    session_id: str,
    customer_id: int,
) -> bool:
    """
    End a chat session.
    Triggers summarise_session Celery job.
    """
    session = await _get_session(db, session_id, customer_id)
    if session is None:
        return False

    session.status = "ended"
    session.ended_at = datetime.now(timezone.utc)
    await db.flush()

    # Clear Redis session
    await session_store.clear_session(session_id)

    # Trigger async summarisation
    try:
        from app.jobs.agent_jobs import summarise_session
        summarise_session.delay(session_id, customer_id)
    except Exception as e:
        logger.warning("Failed to trigger summarise_session: %s", str(e))

    return True


# ── Private helpers ──────────────────────────────────────────────────


async def _get_session(
    db: AsyncSession,
    session_id: str,
    customer_id: int,
) -> ChatSession | None:
    """Get session owned by customer."""
    result = await db.execute(
        select(ChatSession).where(
            and_(
                ChatSession.id == session_id,
                ChatSession.customer_id == customer_id,
            )
        )
    )
    return result.scalar_one_or_none()


async def _create_session(
    db: AsyncSession,
    customer_id: int,
    vehicle_id: int | None = None,
) -> ChatSession:
    """Create a new chat session."""
    session = ChatSession(
        id=str(uuid.uuid4()),
        customer_id=customer_id,
        vehicle_id=vehicle_id,
        messages=[],
    )
    db.add(session)
    await db.flush()
    await db.refresh(session)
    return session


async def _get_vehicle(
    db: AsyncSession,
    vehicle_id: int,
) -> Vehicle | None:
    """Get vehicle by ID."""
    result = await db.execute(
        select(Vehicle).where(Vehicle.id == vehicle_id)
    )
    return result.scalar_one_or_none()


async def _call_llm(messages: list[dict]) -> str:
    """
    Call the LLM (Claude) with the assembled messages.

    In dev mode (no API key), returns a mock response.
    """
    if not settings.ANTHROPIC_API_KEY:
        return _mock_llm_response(messages)

    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

        # Separate system message from conversation
        system_content = ""
        conversation = []
        for msg in messages:
            if msg["role"] == "system":
                system_content = msg["content"]
            else:
                conversation.append(msg)

        response = await client.messages.create(
            model=settings.CHATBOT_LLM_MODEL,
            max_tokens=1024,
            system=system_content,
            messages=conversation,
        )

        return response.content[0].text

    except Exception as e:
        logger.error("LLM call failed: %s", str(e))
        return (
            "I'm sorry, I'm having trouble processing your request right now. "
            "Please try again in a moment."
        )


def _mock_llm_response(messages: list[dict]) -> str:
    """Generate a mock response for dev mode."""
    user_msg = messages[-1]["content"] if messages else ""
    user_lower = user_msg.lower()

    # Simple keyword matching for dev mode
    if any(w in user_lower for w in ["noise", "sound", "knocking", "vibrat"]):
        return (
            "I can help with that. To narrow it down — which vehicle is this about?\n\n"
            "```card\n"
            '{"type": "symptom_card", "title": "Possible causes", "causes": ['
            '{"label": "Low engine oil pressure", "urgency": "high", "urgency_color": "red", "action": "Check oil level immediately"}, '
            '{"label": "Worn engine bearings", "urgency": "medium", "urgency_color": "orange", "action": "Needs professional inspection"}, '
            '{"label": "Carbon buildup", "urgency": "low", "urgency_color": "yellow", "action": "Can wait until next service"}'
            "]}\n```\n\n"
            "Has your oil warning light come on recently?\n\n"
            "```quick_replies\n"
            '["Yes, the oil light is on", "No warning lights", "I\'m not sure"]\n'
            "```"
        )
    elif any(w in user_lower for w in ["oil", "change", "service", "interval"]):
        return (
            "Based on your vehicle's maintenance schedule, here's the current status:\n\n"
            "```card\n"
            '{"type": "vehicle_health_card", "vehicle": "Your Vehicle", "intervals": ['
            '{"service": "Oil Change", "due_km": 45000, "current_km": null, "last_done": null, "status": "unknown"}, '
            '{"service": "Tyre Rotation", "due_km": 10000, "current_km": null, "last_done": null, "status": "ok"}'
            "]}\n```\n\n"
            "When was your last oil change?\n\n"
            "```quick_replies\n"
            '["Within the last month", "A few months ago", "I don\'t remember"]\n'
            "```"
        )
    elif any(w in user_lower for w in ["warning", "light", "dashboard"]):
        return (
            "I can help identify that warning light.\n\n"
            "```card\n"
            '{"type": "warning_light_card", "light_name": "Check Engine Light", '
            '"icon": "engine", "color": "yellow", "urgency": "medium", '
            '"what_it_means": "The engine management system has detected an issue. This could range from a loose fuel cap to a more serious engine fault.", '
            '"immediate_action": "Check your fuel cap is tight. If the light remains, book an engine diagnostic.", '
            '"can_drive": true, '
            '"drive_note": "Safe to drive short distances but get it checked within a week."'
            "}\n```\n\n"
            "Is the light solid or flashing?\n\n"
            "```quick_replies\n"
            '["Solid/steady", "Flashing/blinking", "It comes and goes"]\n'
            "```"
        )
    else:
        return (
            "I'm your vehicle maintenance assistant. I can help with:\n"
            "- Diagnosing symptoms (noises, vibrations, warning lights)\n"
            "- Service interval reminders\n"
            "- Explaining what services involve\n"
            "- Tracking your service history on Torqe\n\n"
            "What would you like to know about?\n\n"
            "```quick_replies\n"
            '["My car is making a noise", "When is my next service due?", "What does a warning light mean?"]\n'
            "```"
        )
