"""Tests for MOD-027 WhatsApp Cloud API integration (ARCH-024, #22)."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest_asyncio
from sqlalchemy import select

from app.dependencies.auth import get_current_user
from app.integrations.whatsapp import verify_signature
from app.main import app
from app.models.user import User
from app.models.whatsapp import WhatsAppConversation
from app.services.whatsapp_service import is_window_open, send_to_customer

_VERIFY = "/api/v1/webhooks/whatsapp"
_INBOUND = "/api/v1/webhooks/whatsapp"
_OPT_IN = "/api/v1/customers/me/whatsapp/opt-in"
_NOW = datetime(2026, 5, 17, 12, 0, tzinfo=timezone.utc)


# ── signature verification (pure) ────────────────────────────────────


def test_verify_signature_accepts_a_correct_hmac():
    body = b'{"hello":"world"}'
    secret = "app-secret"
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_signature(body, f"sha256={digest}", secret) is True


def test_verify_signature_rejects_a_wrong_hmac():
    assert verify_signature(b"body", "sha256=deadbeef", "secret") is False


def test_verify_signature_rejects_a_missing_prefix():
    assert verify_signature(b"body", "deadbeef", "secret") is False


# ── 24-hour window (pure) ────────────────────────────────────────────


def test_window_is_open_when_expiry_is_in_the_future():
    assert is_window_open(_NOW + timedelta(hours=1), _NOW) is True


def test_window_is_closed_when_expiry_has_passed():
    assert is_window_open(_NOW - timedelta(hours=1), _NOW) is False


def test_window_is_closed_when_never_set():
    assert is_window_open(None, _NOW) is False


# ── webhook verification handshake ───────────────────────────────────


async def test_webhook_verification_echoes_the_challenge(client, monkeypatch):
    monkeypatch.setattr(
        "app.config.settings.WHATSAPP_VERIFY_TOKEN", "verify-tok"
    )
    resp = await client.get(
        _VERIFY,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "verify-tok",
            "hub.challenge": "challenge-123",
        },
    )
    assert resp.status_code == 200
    assert resp.text == "challenge-123"


async def test_webhook_verification_rejects_a_wrong_token(client, monkeypatch):
    monkeypatch.setattr(
        "app.config.settings.WHATSAPP_VERIFY_TOKEN", "verify-tok"
    )
    resp = await client.get(
        _VERIFY,
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong"},
    )
    assert resp.status_code == 403


# ── inbound webhook: signature + window refresh ──────────────────────


def _sign(body: bytes, secret: str = "") -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def _make_customer(db, email, phone):
    user = User(name="WA Cust", email=email, phone=phone,
                password_hash="x", role="customer", status="active",
                kyc_status="verified")
    db.add(user)
    await db.flush()
    return user


async def test_inbound_webhook_rejects_an_invalid_signature(client):
    resp = await client.post(
        _INBOUND, content=b'{"entry":[]}',
        headers={"X-Hub-Signature-256": "sha256=bad"},
    )
    assert resp.status_code == 400


async def test_inbound_webhook_opens_the_window_for_a_customer_message(
    client, db
):
    customer = await _make_customer(db, "wain1@test.com", "919990001111")
    db.add(WhatsAppConversation(
        customer_id=customer.id, wa_phone="919990001111", opted_in=True,
    ))
    await db.flush()

    payload = {
        "entry": [
            {"changes": [
                {"value": {"messages": [
                    {"from": "919990001111", "type": "text"}
                ]}}
            ]}
        ]
    }
    body = json.dumps(payload).encode()
    resp = await client.post(
        _INBOUND, content=body,
        headers={"X-Hub-Signature-256": _sign(body)},
    )
    assert resp.status_code == 200

    conv = (await db.execute(
        select(WhatsAppConversation)
    )).scalars().one()
    assert conv.window_expires_at is not None
    assert conv.window_expires_at > datetime.now(timezone.utc)


# ── customer opt-in ──────────────────────────────────────────────────


@pytest_asyncio.fixture
async def act_as(client):
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


async def test_opt_in_creates_an_opted_in_conversation(act_as, db):
    customer = await _make_customer(db, "waopt@test.com", "919990002222")
    resp = await act_as(customer).post(_OPT_IN)
    assert resp.status_code == 200
    assert resp.json()["opted_in"] is True

    conv = (await db.execute(
        select(WhatsAppConversation)
    )).scalars().one()
    assert conv.customer_id == customer.id
    assert conv.wa_phone == "919990002222"


# ── send: opt-in gate + window-based mode ────────────────────────────


class _Recorder:
    def __init__(self):
        self.calls: list = []

    async def __call__(self, *args):
        self.calls.append(args)
        return {"mock": True}


async def test_send_is_refused_when_the_customer_has_not_opted_in(db):
    customer = await _make_customer(db, "wasend1@test.com", "919990003333")
    db.add(WhatsAppConversation(
        customer_id=customer.id, wa_phone="919990003333", opted_in=False,
    ))
    await db.flush()
    text_sender = _Recorder()

    result = await send_to_customer(
        db, customer.id, "hello", send_text=text_sender,
        send_template=_Recorder(),
    )
    assert result.sent is False
    assert result.reason == "not_opted_in"
    assert text_sender.calls == []


async def test_send_uses_free_form_text_inside_the_window(db):
    customer = await _make_customer(db, "wasend2@test.com", "919990004444")
    db.add(WhatsAppConversation(
        customer_id=customer.id, wa_phone="919990004444", opted_in=True,
        window_expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    ))
    await db.flush()
    text_sender, template_sender = _Recorder(), _Recorder()

    result = await send_to_customer(
        db, customer.id, "your service is due",
        send_text=text_sender, send_template=template_sender,
    )
    assert result.sent is True
    assert result.mode == "free_form"
    assert len(text_sender.calls) == 1
    assert template_sender.calls == []


async def test_send_falls_back_to_template_outside_the_window(db):
    customer = await _make_customer(db, "wasend3@test.com", "919990005555")
    db.add(WhatsAppConversation(
        customer_id=customer.id, wa_phone="919990005555", opted_in=True,
        window_expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
    ))
    await db.flush()
    text_sender, template_sender = _Recorder(), _Recorder()

    result = await send_to_customer(
        db, customer.id, "your service is due",
        send_text=text_sender, send_template=template_sender,
    )
    assert result.sent is True
    assert result.mode == "template"
    assert text_sender.calls == []
    assert len(template_sender.calls) == 1
