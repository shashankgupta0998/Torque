"""Tests for MOD-025 chatbot source citation (ARCH-026, #19)."""
import pytest_asyncio

from app.agent.knowledge_citation import (
    Citation,
    format_citations_for_prompt,
    rank_citations,
    select_citations,
)
from app.dependencies.auth import get_current_user
from app.main import app
from app.models.knowledge import KnowledgeItem, KnowledgeSource
from app.models.user import User
from app.models.vehicle import Vehicle


def _item(item_id, content, trust_tier, claim_type="spec", make="Maruti"):
    it = KnowledgeItem(
        source_id=1, content=content, claim_type=claim_type,
        trust_tier=trust_tier, make=make, ingestion_status="approved",
    )
    it.id = item_id
    return it


# ── ranking: higher trust outranks lower trust ───────────────────────

def test_higher_trust_source_outranks_lower_trust():
    rows = [
        (_item(1, "engine oil change interval guidance", "low"), "Blog"),
        (_item(2, "engine oil change interval guidance", "gold"), "Torqe Reviews"),
        (_item(3, "engine oil change interval guidance", "baseline"), "Forum"),
    ]
    ranked = rank_citations(rows, "engine oil change interval")
    assert [c.trust_tier for c in ranked] == ["gold", "baseline", "low"]


def test_irrelevant_items_are_dropped():
    rows = [
        (_item(1, "tyre pressure and rotation advice", "gold"), "Manual"),
        (_item(2, "engine oil change interval guidance", "low"), "Blog"),
    ]
    ranked = rank_citations(rows, "engine oil change")
    assert len(ranked) == 1
    assert ranked[0].trust_tier == "low"


def test_marketing_claim_is_flagged():
    rows = [(_item(1, "premium synthetic oil best protection", "low",
                    claim_type="marketing"), "BrandX")]
    ranked = rank_citations(rows, "synthetic oil protection")
    assert ranked[0].is_marketing is True


def test_relevance_breaks_ties_within_a_trust_tier():
    rows = [
        (_item(1, "oil", "high"), "A"),
        (_item(2, "oil change interval filter guidance", "high"), "B"),
    ]
    ranked = rank_citations(rows, "oil change interval filter")
    assert [c.source_name for c in ranked] == ["B", "A"]


# ── prompt formatting ────────────────────────────────────────────────

def test_marketing_citation_carries_a_warning_in_the_prompt():
    cites = [Citation("BrandX", "low", "marketing", "best oil ever", True)]
    text = format_citations_for_prompt(cites)
    assert "MARKETING CLAIM" in text


def test_empty_citations_format_is_graceful():
    assert "No Torqe-curated" in format_citations_for_prompt([])


# ── DB: only approved items are cited ────────────────────────────────

async def _seed(db, *, content, trust_tier, status, make="Maruti",
                claim_type="spec"):
    src = KnowledgeSource(name=f"{trust_tier} src",
                          source_type="editorial", trust_tier=trust_tier)
    db.add(src)
    await db.flush()
    db.add(KnowledgeItem(
        source_id=src.id, content=content, claim_type=claim_type,
        trust_tier=trust_tier, make=make, ingestion_status=status,
    ))
    await db.flush()


async def test_only_approved_items_are_cited(db):
    await _seed(db, content="engine oil change interval", trust_tier="high",
                status="approved")
    await _seed(db, content="engine oil change interval", trust_tier="gold",
                status="pending")
    await _seed(db, content="engine oil change interval", trust_tier="low",
                status="rejected")
    cites = await select_citations(db, make="Maruti", query="engine oil change")
    assert len(cites) == 1
    assert cites[0].trust_tier == "high"


async def test_general_scoped_items_apply_to_any_make(db):
    await _seed(db, content="brake fluid replacement guidance",
                trust_tier="high", status="approved", make=None)
    cites = await select_citations(db, make="Honda",
                                   query="brake fluid replacement")
    assert len(cites) == 1


async def test_no_make_yields_no_citations(db):
    cites = await select_citations(db, make=None, query="anything")
    assert cites == []


# ── end-to-end: the chatbot endpoint returns citations ───────────────


@pytest_asyncio.fixture
async def act_as(client):
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


async def test_agent_message_response_carries_citations(act_as, db):
    customer = User(
        name="Cite Cust", email="citecust@test.com", phone="9400000077",
        password_hash="x", role="customer", status="active",
        kyc_status="verified",
    )
    db.add(customer)
    await db.flush()
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="RJ14CITE1",
        make="Maruti", model_name="Swift", year=2021, vehicle_type="car",
        rc_owner_name="C", verification_status="verified",
    )
    db.add(vehicle)
    await _seed(db, content="engine oil change interval is 10000 km",
                trust_tier="high", status="approved", make="Maruti")
    await db.flush()

    resp = await act_as(customer).post(
        "/api/v1/agent/message",
        json={"message": "what is my engine oil change interval",
              "vehicle_id": vehicle.id},
    )
    assert resp.status_code == 200
    citations = resp.json()["citations"]
    assert len(citations) == 1
    assert citations[0]["trust_tier"] == "high"
    assert citations[0]["is_marketing"] is False
