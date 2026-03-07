"""
Response parser — MOD-023B (TASK-V1.1-017)

Parses LLM output into structured components:
  - Text response
  - Rich card(s) if any
  - Quick reply buttons if any

Agent spec §5: All 5 card types have fixed JSON schemas.
RULE-V1.1-008: Rich card schema validated before returning to frontend.
"""
import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Valid card types (Agent spec §5)
VALID_CARD_TYPES = {
    "symptom_card",
    "vehicle_health_card",
    "warning_light_card",
    "booking_history_card",
    "service_summary_card",
}

# Regex patterns for extracting structured data from LLM output
CARD_PATTERN = re.compile(
    r"```card\s*\n(.*?)\n```",
    re.DOTALL,
)
QUICK_REPLIES_PATTERN = re.compile(
    r"```quick_replies\s*\n(.*?)\n```",
    re.DOTALL,
)


def parse_response(raw_text: str) -> dict[str, Any]:
    """
    Parse LLM raw text output into structured response.

    Returns:
        {
            "reply": str,          # Clean text response
            "card": dict | None,   # Rich card data if present
            "quick_replies": list | None,  # Quick reply suggestions
        }
    """
    card = None
    quick_replies = None
    clean_text = raw_text

    # Extract card JSON
    card_match = CARD_PATTERN.search(raw_text)
    if card_match:
        try:
            card_json = card_match.group(1).strip()
            card = json.loads(card_json)

            # Validate card type
            card_type = card.get("type")
            if card_type not in VALID_CARD_TYPES:
                logger.warning("Invalid card type: %s", card_type)
                card = None
            else:
                card = _validate_card(card)
        except json.JSONDecodeError as e:
            logger.warning("Failed to parse card JSON: %s", str(e))
            card = None

        # Remove card block from text
        clean_text = CARD_PATTERN.sub("", clean_text)

    # Extract quick replies
    qr_match = QUICK_REPLIES_PATTERN.search(clean_text)
    if qr_match:
        try:
            qr_json = qr_match.group(1).strip()
            quick_replies = json.loads(qr_json)
            if not isinstance(quick_replies, list):
                quick_replies = None
            else:
                # Max 3 quick replies
                quick_replies = quick_replies[:3]
        except json.JSONDecodeError as e:
            logger.warning("Failed to parse quick_replies JSON: %s", str(e))
            quick_replies = None

        clean_text = QUICK_REPLIES_PATTERN.sub("", clean_text)

    # Clean up whitespace
    clean_text = clean_text.strip()
    # Remove any remaining markdown code blocks
    clean_text = re.sub(r"```\w*\n?", "", clean_text).strip()

    return {
        "reply": clean_text,
        "card": card,
        "quick_replies": quick_replies,
    }


def _validate_card(card: dict) -> dict | None:
    """
    Validate a card against its schema.
    Returns the card if valid, None if invalid.
    Frontend must never render a card with missing required fields.
    """
    card_type = card.get("type")

    if card_type == "symptom_card":
        if not card.get("title") or not card.get("causes"):
            logger.warning("symptom_card missing title or causes")
            return None
        for cause in card.get("causes", []):
            if not cause.get("label") or not cause.get("urgency"):
                logger.warning("symptom_card cause missing label or urgency")
                return None

    elif card_type == "vehicle_health_card":
        if not card.get("vehicle") or not card.get("intervals"):
            logger.warning("vehicle_health_card missing vehicle or intervals")
            return None

    elif card_type == "warning_light_card":
        required = ["light_name", "urgency", "what_it_means"]
        for field in required:
            if not card.get(field):
                logger.warning("warning_light_card missing %s", field)
                return None

    elif card_type == "booking_history_card":
        if not card.get("vehicle") or not isinstance(card.get("history"), list):
            logger.warning("booking_history_card missing vehicle or history")
            return None

    elif card_type == "service_summary_card":
        required = ["service_name", "what_it_involves", "why_it_matters"]
        for field in required:
            if not card.get(field):
                logger.warning("service_summary_card missing %s", field)
                return None

    return card
