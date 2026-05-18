"""Tests for MOD-028 buddy over WhatsApp + monthly schedule (#24)."""
import hashlib
import hmac
import json

from sqlalchemy import select

from app.jobs.buddy_jobs import run_checkins
from app.models.buddy import BuddyConversation
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import VehicleUsage
from app.models.whatsapp import WhatsAppConversation
from app.services import buddy_service

_INBOUND = "/api/v1/webhooks/whatsapp"


# ── seeding helpers ──────────────────────────────────────────────────


async def _seed_customer(db, email, phone):
    user = User(name="Buddy Cust", email=email, phone=phone,
                password_hash="x", role="customer", status="active",
                kyc_status="verified")
    db.add(user)
    await db.flush()
    return user


async def _seed_vehicle(db, customer_id, reg):
    vehicle = Vehicle(
        customer_id=customer_id, registration_number=reg,
        make="Maruti", model_name="Swift", year=2021, vehicle_type="car",
        rc_owner_name="C", verification_status="verified",
    )
    db.add(vehicle)
    await db.flush()
    db.add(VehicleUsage(
        vehicle_id=vehicle.id, terrain_profile="city",
        monthly_km_band="500_1500", profile_source="registration",
    ))
    await db.flush()
    return vehicle


async def _fake_send(db, customer_id, text):
    """Stand-in for whatsapp_service.send_to_customer — records nothing."""
    return None


# ── start_checkin: one open conversation per customer ────────────────


async def test_start_checkin_opens_a_conversation(db):
    customer = await _seed_customer(db, "bw1@test.com", "919990010001")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14BW1")

    conv = await buddy_service.start_checkin(db, customer.id, vehicle.id)
    assert conv is not None
    assert conv.status == "open"


async def test_only_one_open_conversation_per_customer(db):
    customer = await _seed_customer(db, "bw2@test.com", "919990010002")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14BW2")

    first = await buddy_service.start_checkin(db, customer.id, vehicle.id)
    second = await buddy_service.start_checkin(db, customer.id, vehicle.id)
    assert first is not None
    assert second is None  # the one-open guard (AC4)


# ── advance: the conversation runs and completes ─────────────────────


async def test_advance_runs_the_conversation_to_completion(db):
    customer = await _seed_customer(db, "bw3@test.com", "919990010003")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14BW3")
    await buddy_service.start_checkin(db, customer.id, vehicle.id)

    replies = [
        "hi there",                  # opens — asks trip_pattern
        "mostly short trips",        # → trip_pattern
        "just personal use",         # → use_type
        "a small rattle over bumps",  # → recent_issue, conversation ends
    ]
    conv = None
    for reply in replies:
        conv = await buddy_service.advance(
            db, customer.id, reply, send=_fake_send
        )

    assert conv.status == "completed"
    usage = await db.get(VehicleUsage, vehicle.id)
    assert usage.trip_pattern == "short_trips"
    assert usage.profile_source == "buddy_agent"


async def test_advance_returns_none_with_no_open_conversation(db):
    customer = await _seed_customer(db, "bw4@test.com", "919990010004")
    result = await buddy_service.advance(
        db, customer.id, "hello?", send=_fake_send
    )
    assert result is None


# ── monthly job: starts a check-in per opted-in customer ─────────────


async def test_monthly_job_starts_checkins_for_opted_in_customers(db):
    sent: list = []

    async def _fake_template(wa_phone, template, params):
        sent.append((wa_phone, template, params))
        return {"mock": True}

    opted = await _seed_customer(db, "bw5@test.com", "919990010005")
    await _seed_vehicle(db, opted.id, "RJ14BW5")
    db.add(WhatsAppConversation(
        customer_id=opted.id, wa_phone="919990010005", opted_in=True,
    ))
    not_opted = await _seed_customer(db, "bw6@test.com", "919990010006")
    await _seed_vehicle(db, not_opted.id, "RJ14BW6")
    db.add(WhatsAppConversation(
        customer_id=not_opted.id, wa_phone="919990010006", opted_in=False,
    ))
    await db.flush()

    result = await run_checkins(db, send_template=_fake_template)
    assert result["started"] == 1          # only the opted-in customer
    assert len(sent) == 1                   # opener sent as a template
    assert sent[0][0] == "919990010005"

    opens = (await db.execute(
        select(BuddyConversation).where(BuddyConversation.status == "open")
    )).scalars().all()
    assert len(opens) == 1


# ── inbound webhook advances an open buddy conversation ──────────────


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(b"", body, hashlib.sha256).hexdigest()


async def test_inbound_webhook_advances_the_buddy_conversation(client, db):
    customer = await _seed_customer(db, "bw7@test.com", "919990010007")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14BW7")
    db.add(WhatsAppConversation(
        customer_id=customer.id, wa_phone="919990010007", opted_in=True,
    ))
    await buddy_service.start_checkin(db, customer.id, vehicle.id)
    await db.flush()

    payload = {
        "entry": [
            {"changes": [
                {"value": {"messages": [
                    {"from": "919990010007", "type": "text",
                     "text": {"body": "sure, happy to chat"}}
                ]}}
            ]}
        ]
    }
    body = json.dumps(payload).encode()
    resp = await client.post(
        _INBOUND, content=body, headers={"X-Hub-Signature-256": _sign(body)},
    )
    assert resp.status_code == 200

    conv = (await db.execute(select(BuddyConversation))).scalars().one()
    assert conv.state["turns"] >= 1  # the engine advanced
