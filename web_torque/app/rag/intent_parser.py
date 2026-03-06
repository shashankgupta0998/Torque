"""
Intent parser — MOD-022, §8.

Sends the raw customer query to LLM and extracts structured intent:
  - symptom description
  - is_vague flag
  - needs_web_search flag
  - service_category_hints
  - urgency level

Dev mode: When ANTHROPIC_API_KEY is empty, returns a sensible mock.
"""

from __future__ import annotations

import json
import logging
from typing import TypedDict

from app.config import settings

logger = logging.getLogger(__name__)


class ParsedIntent(TypedDict):
    symptom: str
    is_vague: bool
    needs_web_search: bool
    service_category_hints: list[str]
    vehicle_hint_in_query: str | None
    urgency: str  # "normal" | "urgent"


# Service categories we can map to (must match existing service_categories table)
KNOWN_CATEGORIES = [
    "oil change", "general service", "brake service", "tyre service",
    "ac service", "body work", "electrical", "engine repair",
    "engine diagnostic", "clutch repair", "suspension", "detailing",
    "battery replacement", "wheel alignment", "car wash",
]

_INTENT_PROMPT = """You are a vehicle service assistant. Analyze the customer's query and extract structured intent.

Known service categories: {categories}

Customer query: "{query}"

Return ONLY a JSON object with these fields:
- "symptom": string — the core issue described (normalize to a clear phrase)
- "is_vague": boolean — true if the query describes symptoms rather than a specific service
- "needs_web_search": boolean — true if the query is vague/symptom-based and web research would help
- "service_category_hints": string[] — likely service categories from the known list
- "vehicle_hint_in_query": string|null — if the query mentions a vehicle make/model
- "urgency": "normal"|"urgent" — "urgent" for safety-critical issues like brake failure, car won't start

Examples:
- "AC not cooling" → {{"symptom":"AC not cooling","is_vague":false,"needs_web_search":false,"service_category_hints":["ac service"],"vehicle_hint_in_query":null,"urgency":"normal"}}
- "weird noise from engine" → {{"symptom":"engine making weird noise","is_vague":true,"needs_web_search":true,"service_category_hints":["engine diagnostic","engine repair"],"vehicle_hint_in_query":null,"urgency":"normal"}}
- "brakes failed completely" → {{"symptom":"complete brake failure","is_vague":false,"needs_web_search":false,"service_category_hints":["brake service"],"vehicle_hint_in_query":null,"urgency":"urgent"}}

Return ONLY the JSON object, no markdown or explanation."""


async def parse_intent(query: str) -> ParsedIntent:
    """Parse customer query into structured intent using LLM.

    Dev mode: returns mock intent based on keyword matching when
    ANTHROPIC_API_KEY is empty.
    """
    if not settings.ANTHROPIC_API_KEY:
        return _mock_parse(query)

    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        message = await client.messages.create(
            model=settings.RAG_LLM_MODEL,
            max_tokens=500,
            messages=[
                {
                    "role": "user",
                    "content": _INTENT_PROMPT.format(
                        categories=", ".join(KNOWN_CATEGORIES),
                        query=query,
                    ),
                }
            ],
        )

        raw = message.content[0].text.strip()
        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
            raw = raw.rsplit("```", 1)[0]

        parsed = json.loads(raw)
        return ParsedIntent(
            symptom=parsed.get("symptom", query),
            is_vague=parsed.get("is_vague", True),
            needs_web_search=parsed.get("needs_web_search", True),
            service_category_hints=parsed.get("service_category_hints", []),
            vehicle_hint_in_query=parsed.get("vehicle_hint_in_query"),
            urgency=parsed.get("urgency", "normal"),
        )

    except Exception as e:
        logger.warning("Intent parsing failed, using fallback: %s", e)
        return _mock_parse(query)


def _mock_parse(query: str) -> ParsedIntent:
    """Dev mode fallback — keyword-based intent extraction."""
    q = query.lower()

    # Direct category matches
    category_keywords: dict[str, list[str]] = {
        "oil change": ["oil change", "oil service"],
        "general service": ["general service", "regular service", "maintenance"],
        "brake service": ["brake", "braking"],
        "tyre service": ["tyre", "tire", "puncture", "wheel"],
        "ac service": ["ac ", "air condition", "cooling", "ac not"],
        "body work": ["dent", "scratch", "paint", "body"],
        "electrical": ["electrical", "wiring", "lights", "battery"],
        "engine repair": ["engine", "motor"],
        "engine diagnostic": ["noise", "vibration", "shaking", "engine light"],
        "clutch repair": ["clutch"],
        "suspension": ["suspension", "shock absorber", "bumpy"],
        "detailing": ["detailing", "polish", "wax"],
        "battery replacement": ["battery", "won't start", "dead battery"],
        "wheel alignment": ["alignment", "pulling"],
        "car wash": ["wash", "clean"],
    }

    hints = []
    for cat, keywords in category_keywords.items():
        if any(kw in q for kw in keywords):
            hints.append(cat)

    # Determine vagueness — symptom words indicate vague queries
    vague_indicators = [
        "noise", "sound", "vibrat", "shak", "weird", "strange",
        "problem", "issue", "wrong", "smell", "leak", "smoke",
    ]
    is_vague = any(v in q for v in vague_indicators) or len(hints) == 0

    if not hints:
        hints = ["general service"]

    return ParsedIntent(
        symptom=query.strip(),
        is_vague=is_vague,
        needs_web_search=is_vague,
        service_category_hints=hints[:3],
        vehicle_hint_in_query=None,
        urgency="urgent" if any(u in q for u in ["fail", "won't start", "emergency"]) else "normal",
    )
