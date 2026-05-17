"""Characterization tests for payment + KYC webhook security (SPECS §4)."""

import hashlib
import hmac
import json

from app.config import settings
from app.models.payment import PaymentEvent

_RAZORPAY = "/api/v1/webhooks/razorpay"
_SUREPASS_AADHAAR = "/api/v1/webhooks/surepass/aadhaar"


async def test_razorpay_webhook_rejects_invalid_signature(client):
    resp = await client.post(
        _RAZORPAY,
        json={"event": "payment.captured", "payload": {}},
        headers={"X-Razorpay-Signature": "not-a-valid-signature"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_razorpay_webhook_rejects_missing_signature(client):
    resp = await client.post(
        _RAZORPAY, json={"event": "payment.captured", "payload": {}}
    )
    assert resp.status_code == 400


async def test_surepass_aadhaar_webhook_rejects_invalid_signature(client):
    resp = await client.post(
        _SUREPASS_AADHAAR,
        json={"customer_id": 1, "data": {}},
        headers={"X-Surepass-Signature": "not-a-valid-signature"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def _razorpay_signature(raw_body: bytes) -> str:
    # Mirrors razorpay_client.verify_webhook_signature: HMAC-SHA256 hex
    # digest of the raw body keyed with RAZORPAY_WEBHOOK_SECRET (utf-8).
    secret = settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8")
    return hmac.new(secret, raw_body, hashlib.sha256).hexdigest()


async def test_razorpay_webhook_is_idempotent_on_duplicate_event(client, db, monkeypatch):
    # RAZORPAY_WEBHOOK_SECRET defaults to "" in the test env; verify_webhook_signature
    # rejects any request when the secret is empty. Set a real secret so the HMAC
    # check passes and the idempotency short-circuit (step 2) is what's exercised.
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "test-webhook-secret")

    event_id = "pay_duplicatetest123"

    # A PaymentEvent with this gateway_event_id already exists
    db.add(PaymentEvent(
        gateway_event_id=event_id,
        event_type="payment.captured",
        booking_id=None,
        amount=0,
        status="processed",
        raw_payload={},
    ))
    await db.commit()

    payload = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": event_id, "amount": 5000, "notes": {}}}},
    }
    raw = json.dumps(payload).encode()
    resp = await client.post(
        _RAZORPAY,
        content=raw,
        headers={
            "X-Razorpay-Signature": _razorpay_signature(raw),
            "Content-Type": "application/json",
        },
    )

    assert resp.status_code == 200
    assert resp.json() == {"success": True}
