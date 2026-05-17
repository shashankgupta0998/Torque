"""
Context builder — MOD-023B (TASK-V1.1-017)

Assembles the full LLM prompt for each agent message.
Agent spec §9: System prompt structure.

Components:
  1. System prompt (agent persona + rules)
  2. Memory summaries (cross-session)
  3. Vehicle document data
  4. Booking history
  5. Current session messages (last 20)
  6. Customer's current message
"""
import json
import logging

from app.agent.knowledge_citation import Citation, format_citations_for_prompt
from app.agent.memory_manager import format_memories_for_prompt

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are Torqe's Vehicle Maintenance Assistant — a friendly, knowledgeable vehicle expert. You help customers understand their vehicle, diagnose symptoms, and stay on top of maintenance. You are NOT a booking agent — you give advice and information only.

Rules:
- Only discuss vehicle maintenance topics
- Get all vehicle-specific facts from the Vehicle Document provided
- Never guess specifications — if not in the document, say so clearly
- Use hedged language for diagnosis: "this could be", "commonly caused by"
- Ask one clarifying question at a time
- Keep text responses under 3 sentences before asking a follow-up or showing a card
- Always use ₹ for currency, IST for dates
- When showing a rich card, follow it with a natural conversational question
- If asked about bookings, payments, or anything outside your scope, respond:
  "I'm your vehicle maintenance assistant — I can only help with vehicle and maintenance topics. For booking or payment questions, please contact our support team."
- When the [KNOWLEDGE SOURCES] section is provided, base maintenance facts on it and name the source you relied on. Prefer higher-trust sources. A source tagged "(MARKETING CLAIM)" must be presented as a marketing claim — never asserted as established fact.

Rich Card Types (return as JSON in your response when appropriate):
1. symptom_card — for symptom diagnosis with urgency levels
2. vehicle_health_card — for service interval status
3. warning_light_card — for warning light identification
4. booking_history_card — for service history summary
5. service_summary_card — for explaining a service

When you want to show a rich card, output it as a JSON block wrapped in ```card markers.
When you want to show quick reply suggestions, output them as a JSON array wrapped in ```quick_replies markers."""


def build_messages(
    *,
    memory_summaries: list[dict],
    vehicle_document: dict | None,
    vehicle_caveat: str | None,
    booking_history: list[dict],
    session_messages: list[dict],
    current_message: str,
    vehicle_context: str | None = None,
    citations: list[Citation] | None = None,
) -> list[dict]:
    """
    Build the full message list for the LLM API call.

    Returns a list of {"role": "...", "content": "..."} dicts
    suitable for the Claude Messages API.
    """
    # ── Build system prompt sections ─────────────────────────────────
    sections = [SYSTEM_PROMPT]

    # Memory summaries
    memory_text = format_memories_for_prompt(memory_summaries)
    sections.append(
        f"\n[WHAT YOU KNOW ABOUT THIS CUSTOMER]\n{memory_text}"
    )

    # Vehicle document
    if vehicle_document:
        doc_text = json.dumps(vehicle_document, indent=2, default=str)
        sections.append(f"\n[VEHICLE DOCUMENT]\n{doc_text}")
        if vehicle_caveat:
            sections.append(f"\nNote: {vehicle_caveat}")
    else:
        sections.append(
            "\n[VEHICLE DOCUMENT]\nNo specific vehicle document available. "
            "Use general automotive knowledge and clearly label it as general guidance."
        )

    # Booking history
    if booking_history:
        history_text = json.dumps(booking_history, indent=2, default=str)
        sections.append(
            f"\n[CUSTOMER SERVICE HISTORY ON TORQE]\n{history_text}"
        )
    else:
        sections.append(
            "\n[CUSTOMER SERVICE HISTORY ON TORQE]\nNo completed bookings found."
        )

    # Vehicle context
    if vehicle_context:
        sections.append(f"\n[CURRENT VEHICLE CONTEXT]\n{vehicle_context}")

    # Trust-tiered knowledge sources (ARCH-026) — ranked highest-trust first
    sections.append(
        "\n[KNOWLEDGE SOURCES]\n"
        + format_citations_for_prompt(citations or [])
    )

    system_content = "\n".join(sections)

    # ── Build message list ───────────────────────────────────────────
    messages = [{"role": "system", "content": system_content}]

    # Add session history (last N messages)
    for msg in session_messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role in ("user", "assistant"):
            messages.append({"role": role, "content": content})

    # Add current message
    messages.append({"role": "user", "content": current_message})

    logger.debug(
        "Built context: %d system chars, %d history messages",
        len(system_content), len(session_messages),
    )

    return messages
