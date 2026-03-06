"""
Razorpay SDK wrapper — order creation, HMAC verification, refund.

CLAUDE.md Pattern 4: HMAC verify first, idempotency check second, write third.
BR-PAY-002: All webhook requests verified via HMAC-SHA256 before processing.
ARCH-005: All monetary values as Decimal (never float). Razorpay uses paise (int).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from decimal import Decimal

import razorpay

from app.config import settings

logger = logging.getLogger(__name__)

# ── Razorpay client (lazily initialised to avoid import-time crashes) ─

_client: razorpay.Client | None = None


def _get_client() -> razorpay.Client:
    global _client
    if _client is None:
        _client = razorpay.Client(
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
        )
    return _client


# ── Order creation ────────────────────────────────────────────────────


def create_order(
    amount_inr: Decimal,
    receipt: str,
    notes: dict | None = None,
) -> dict:
    """Create a Razorpay order.

    Args:
        amount_inr: Amount in INR (Decimal). Converted to paise internally.
        receipt:    Unique receipt identifier (e.g. booking idempotency key).
        notes:      Optional metadata attached to the order.

    Returns:
        Razorpay order dict with keys: id, amount, currency, receipt, status, ...
    """
    client = _get_client()
    order_data = {
        "amount": int(amount_inr * 100),  # Razorpay expects paise
        "currency": "INR",
        "receipt": receipt,
        "notes": notes or {},
    }
    logger.info("Creating Razorpay order: receipt=%s amount=%s", receipt, amount_inr)
    return client.order.create(order_data)


# ── Webhook signature verification (BR-PAY-002) ──────────────────────


def verify_webhook_signature(
    raw_body: bytes,
    signature: str,
    secret: str,
) -> bool:
    """Verify Razorpay webhook HMAC-SHA256 signature.

    BR-PAY-002: Must be called BEFORE any processing.
    AC-SEC-005: Invalid signature → 400, no processing.

    Args:
        raw_body:  Raw request body bytes.
        signature: Value of X-Razorpay-Signature header.
        secret:    RAZORPAY_WEBHOOK_SECRET from settings.

    Returns:
        True if signature is valid.
    """
    if not signature or not secret:
        return False

    expected = hmac.new(
        secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected, signature)


# ── Payment verification ──────────────────────────────────────────────


def verify_payment_signature(attributes: dict) -> bool:
    """Verify Razorpay payment signature (client-side checkout verification).

    Args:
        attributes: Dict with razorpay_order_id, razorpay_payment_id, razorpay_signature.

    Returns:
        True if signature is valid.
    """
    client = _get_client()
    try:
        client.utility.verify_payment_signature(attributes)
        return True
    except razorpay.errors.SignatureVerificationError:
        return False


# ── Refund ────────────────────────────────────────────────────────────


def refund_payment(payment_id: str, amount_paise: int) -> dict:
    """Issue a partial or full refund on a captured payment.

    BR-CANCEL-008: Called from Celery task with exponential backoff.

    Args:
        payment_id:   Razorpay payment ID (pay_XXXXX).
        amount_paise: Refund amount in paise.

    Returns:
        Razorpay refund dict.
    """
    client = _get_client()
    logger.info(
        "Issuing refund: payment_id=%s amount_paise=%d", payment_id, amount_paise
    )
    return client.payment.refund(payment_id, amount_paise)


# ── Fetch payment details ────────────────────────────────────────────


def fetch_payment(payment_id: str) -> dict:
    """Fetch payment details from Razorpay (used in reconciliation)."""
    client = _get_client()
    return client.payment.fetch(payment_id)
