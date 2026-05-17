"""Tests for the MOD-029 knowledge ingestion gate (SPECS §19.7, ARCH-028)."""
from sqlalchemy import select

import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.knowledge import ExpertCurationLog, KnowledgeSource
from app.models.user import User
from app.repositories import knowledge_repo

_QUEUE = "/api/v1/expert/curation/queue"
_APPROVE = "/api/v1/expert/curation/{id}/approve"
_REJECT = "/api/v1/expert/curation/{id}/reject"


@pytest_asyncio.fixture
async def gate(db):
    """An expert user + a knowledge source, with a pending-item helper."""
    from types import SimpleNamespace

    expert = User(
        name="Curator", email="curator@test.com", phone="9300000001",
        password_hash="x", role="expert", status="active",
    )
    db.add(expert)
    await db.flush()
    source = KnowledgeSource(
        name="CarWale", source_type="owner_community", trust_tier="baseline",
    )
    db.add(source)
    await db.flush()

    async def make_pending(content="Oil change every 10,000 km.", **kw):
        return await knowledge_repo.add_pending_item(
            db, source_id=source.id, content=content,
            claim_type=kw.get("claim_type", "subjective"),
            trust_tier=kw.get("trust_tier", "baseline"),
            classifier_flags=kw.get("classifier_flags", []),
        )

    return SimpleNamespace(expert=expert, source=source, make_pending=make_pending)


@pytest_asyncio.fixture
async def as_expert(client, gate):
    app.dependency_overrides[get_current_user] = lambda: gate.expert
    yield client
    app.dependency_overrides.pop(get_current_user, None)


async def test_pending_item_is_not_query_visible(db, gate):
    # AC: scraped content enters pending and is not query-visible
    await gate.make_pending()
    visible = await knowledge_repo.list_query_visible(db)
    assert visible == []


async def test_curation_queue_lists_pending_items(as_expert, gate):
    await gate.make_pending(content="Item one")
    resp = await as_expert.get(_QUEUE)
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["ingestion_status"] == "pending"


async def test_expert_approves_an_item(as_expert, gate, db):
    item = await gate.make_pending()
    resp = await as_expert.post(
        _APPROVE.format(id=item.id),
        json={"claim_type": "spec", "trust_tier": "high"},
    )
    assert resp.status_code == 200
    assert resp.json()["ingestion_status"] == "approved"

    await db.refresh(item)
    assert item.ingestion_status == "approved"
    assert item.approved_by == gate.expert.id
    assert item.approved_at is not None
    assert item.claim_type == "spec"   # expert correction applied
    # AC-EXP-003: a curation log row was written
    logs = (await db.execute(select(ExpertCurationLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].action == "knowledge_approve"


async def test_approved_item_becomes_query_visible(as_expert, gate, db):
    # AC: only approved items appear in chatbot-visible queries
    item = await gate.make_pending()
    await as_expert.post(_APPROVE.format(id=item.id), json={})
    visible = await knowledge_repo.list_query_visible(db)
    assert [v.id for v in visible] == [item.id]


async def test_expert_rejects_an_item(as_expert, gate, db):
    item = await gate.make_pending()
    resp = await as_expert.post(_REJECT.format(id=item.id), json={"note": "spam"})
    assert resp.status_code == 200
    assert resp.json()["ingestion_status"] == "rejected"

    # a rejected item is never query-visible
    visible = await knowledge_repo.list_query_visible(db)
    assert visible == []
    logs = (await db.execute(select(ExpertCurationLog))).scalars().all()
    assert logs[0].action == "knowledge_reject"


async def test_approving_a_non_pending_item_conflicts(as_expert, gate):
    item = await gate.make_pending()
    first = await as_expert.post(_APPROVE.format(id=item.id), json={})
    assert first.status_code == 200
    second = await as_expert.post(_APPROVE.format(id=item.id), json={})
    assert second.status_code == 409


async def test_non_expert_cannot_reach_the_curation_queue(client, gate):
    customer = User(
        name="Cust", email="gatecust@test.com", phone="9300000002",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    # act as the customer
    app.dependency_overrides[get_current_user] = lambda: customer
    try:
        resp = await client.get(_QUEUE)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert resp.status_code == 403
