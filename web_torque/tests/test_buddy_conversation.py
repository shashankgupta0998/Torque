"""Tests for MOD-028 buddy conversation engine (SPECS §19.6, #23).

The engine is driven by a plain harness here — deterministic injected
`extract`/`compose`, no WhatsApp, no LLM (AC: testable without a live
WhatsApp connection).
"""
from app.buddy.conversation import (
    CHECKLIST,
    MAX_TURNS,
    BuddyState,
    is_complete,
    step,
)
from app.buddy.llm import compose, extract
from app.buddy.persist import persist_buddy_data
from app.models.ai_platform import CustomerContext
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import VehicleUsage

_ANSWERS = {
    "trip_pattern": "mixed",
    "use_type": "personal",
    "recent_issue": "a faint rattle over bumps",
}


async def _answer_extract(message, field):
    """Deterministic extractor — returns the scripted answer for the field."""
    return _ANSWERS.get(field.name)


async def _silent_extract(message, field):
    """An uncooperative customer — nothing is ever extracted."""
    return None


async def _echo_compose(field, gathered):
    """Deterministic composer — the field's plain question."""
    return field.question_hint


# ── the conversation gathers the checklist and ends ──────────────────


async def test_conversation_gathers_every_field_and_ends():
    state = BuddyState()
    turn = await step(state, "", extract=_answer_extract, compose=_echo_compose)
    assert turn.done is False

    steps = 0
    while not turn.done and steps < 20:
        turn = await step(
            turn.state, "here you go",
            extract=_answer_extract, compose=_echo_compose,
        )
        steps += 1

    assert turn.done is True
    assert set(state.gathered) == {"trip_pattern", "use_type", "recent_issue"}
    assert state.gathered["trip_pattern"] == "mixed"


# ── the conversation always ends within the turn budget ──────────────


async def test_conversation_ends_within_the_turn_budget():
    state = BuddyState()
    turn = await step(state, "", extract=_silent_extract, compose=_echo_compose)

    steps = 1
    while not turn.done and steps < 50:
        turn = await step(
            turn.state, "uh, dunno",
            extract=_silent_extract, compose=_echo_compose,
        )
        steps += 1

    assert turn.done is True
    assert state.turns <= MAX_TURNS
    assert state.gathered == {}  # the uncooperative customer gave nothing


# ── is_complete ──────────────────────────────────────────────────────


def test_is_complete_when_every_field_gathered():
    state = BuddyState(gathered=dict(_ANSWERS))
    assert is_complete(state) is True


def test_is_complete_when_the_budget_is_spent():
    assert is_complete(BuddyState(turns=MAX_TURNS)) is True


def test_not_complete_midway():
    state = BuddyState(gathered={"trip_pattern": "mixed"}, turns=2)
    assert is_complete(state) is False


# ── template extract / compose (no-model fallback) ───────────────────


async def test_template_extract_matches_a_closed_value():
    trip_pattern = CHECKLIST[0]
    assert await extract("mostly short hops around town", trip_pattern) == "short_trips"


async def test_template_extract_returns_free_text():
    recent_issue = CHECKLIST[2]
    assert await extract("there is a rattle", recent_issue) == "there is a rattle"


async def test_template_extract_returns_none_for_an_empty_reply():
    assert await extract("", CHECKLIST[2]) is None


async def test_template_compose_returns_a_question():
    text = await compose(CHECKLIST[0], {})
    assert text == CHECKLIST[0].question_hint


# ── persistence to vehicle_usage + customer_context ──────────────────


async def test_persist_writes_to_vehicle_usage_and_customer_context(db):
    customer = User(name="Buddy Cust", email="buddy@test.com",
                    phone="9400000123", password_hash="x", role="customer",
                    status="active", kyc_status="verified")
    db.add(customer)
    await db.flush()
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="RJ14BUDDY1",
        make="M", model_name="X", year=2021, vehicle_type="car",
        rc_owner_name="C", verification_status="verified",
    )
    db.add(vehicle)
    await db.flush()
    db.add(VehicleUsage(
        vehicle_id=vehicle.id, terrain_profile="city",
        monthly_km_band="500_1500", profile_source="registration",
    ))
    await db.flush()

    state = BuddyState(gathered=dict(_ANSWERS))
    counts = await persist_buddy_data(state, vehicle.id, customer.id, db)
    assert counts == {"vehicle_usage": 2, "customer_context": 1}

    usage = await db.get(VehicleUsage, vehicle.id)
    assert usage.trip_pattern == "mixed"
    assert usage.use_type == "personal"
    assert usage.profile_source == "buddy_agent"

    context = await db.get(CustomerContext, customer.id)
    assert context.facts["recent_issue"] == "a faint rattle over bumps"
