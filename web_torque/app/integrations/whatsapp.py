"""Meta WhatsApp Cloud API client — MOD-027 (SPECS §19.5, ARCH-024).

Outbound message send + inbound webhook signature verification. HITL: the
real Graph API credentials come from Meta business verification — when
`WHATSAPP_ACCESS_TOKEN` is unset the send functions return a mock dict so the
rest of the system (and the test suite) runs without them (§15.10 pattern).
"""
from __future__ import annotations

import hashlib
import hmac
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def verify_signature(raw_body: bytes, header: str, app_secret: str) -> bool:
    """Verify Meta's `X-Hub-Signature-256` header against the raw request body.

    The header is `sha256=<hex>`; the digest is HMAC-SHA256 of the raw body
    keyed by the app secret. Compared with `compare_digest` (constant time).
    """
    if not header.startswith("sha256="):
        return False
    expected = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


def _dev_mode() -> bool:
    return not settings.WHATSAPP_ACCESS_TOKEN


async def _post(payload: dict) -> dict:
    """POST a message payload to the Graph API messages endpoint."""
    url = (
        f"{settings.WHATSAPP_GRAPH_URL}/"
        f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


async def send_text(wa_phone: str, text: str) -> dict:
    """Send a free-form text message. Allowed only inside the 24-hour window."""
    if _dev_mode():
        logger.info("WhatsApp dev mode — mock text send to %s", wa_phone)
        return {"mock": True, "type": "text", "to": wa_phone}
    return await _post(
        {
            "messaging_product": "whatsapp",
            "to": wa_phone,
            "type": "text",
            "text": {"body": text},
        }
    )


async def send_template(
    wa_phone: str, template_name: str, body_params: list[str]
) -> dict:
    """Send a pre-approved template message — the only kind allowed once the
    24-hour customer-service window has closed."""
    if _dev_mode():
        logger.info("WhatsApp dev mode — mock template send to %s", wa_phone)
        return {
            "mock": True, "type": "template",
            "to": wa_phone, "template": template_name,
        }
    components = (
        [
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": p} for p in body_params
                ],
            }
        ]
        if body_params
        else []
    )
    return await _post(
        {
            "messaging_product": "whatsapp",
            "to": wa_phone,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": "en"},
                "components": components,
            },
        }
    )
