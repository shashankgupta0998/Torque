"""Characterization tests for payment + KYC webhook security (SPECS §4)."""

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
