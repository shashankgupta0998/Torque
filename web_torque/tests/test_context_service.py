"""Tests for the deterministic customer-context assembly service.

MOD-030, ARCH-023, SPECS §19.8 — context assembly is deterministic code,
never an LLM call.
"""
from app.ai_platform import context_service
from app.models.ai_platform import CustomerContext
from app.models.user import User


async def _make_customer(db, email="ctxcust@test.com"):
    user = User(
        name="Context Cust", email=email, phone="9550000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    db.add(user)
    await db.flush()
    return user


async def test_upsert_facts_creates_a_row_for_a_new_customer(db):
    customer = await _make_customer(db)

    row = await context_service.upsert_facts(
        customer.id, {"preferences": {"contact": "whatsapp"}}, db
    )

    assert isinstance(row, CustomerContext)
    assert row.customer_id == customer.id
    assert row.facts == {"preferences": {"contact": "whatsapp"}}


async def test_upsert_facts_merges_without_dropping_untouched_keys(db):
    customer = await _make_customer(db, email="merge@test.com")

    await context_service.upsert_facts(customer.id, {"vehicles": ["Swift 2021"]}, db)
    await context_service.upsert_facts(
        customer.id, {"open_threads": ["brakes squeak"]}, db
    )

    fetched = await db.get(CustomerContext, customer.id)
    # both keys present; the second upsert did not drop the first
    assert fetched.facts == {
        "vehicles": ["Swift 2021"],
        "open_threads": ["brakes squeak"],
    }


async def test_upsert_facts_overwrites_a_touched_key(db):
    customer = await _make_customer(db, email="overwrite@test.com")

    await context_service.upsert_facts(customer.id, {"vehicles": ["Swift 2021"]}, db)
    await context_service.upsert_facts(
        customer.id, {"vehicles": ["Swift 2021", "i20 2023"]}, db
    )

    fetched = await db.get(CustomerContext, customer.id)
    assert fetched.facts["vehicles"] == ["Swift 2021", "i20 2023"]


async def test_assemble_context_renders_only_declared_fields(db):
    customer = await _make_customer(db, email="declared@test.com")
    await context_service.upsert_facts(
        customer.id,
        {
            "vehicles": ["Swift 2021"],
            "open_threads": ["brakes squeak"],
            "preferences": {"contact": "whatsapp"},
        },
        db,
    )

    # specialist declares it needs only vehicles + open_threads
    block = await context_service.assemble_context(
        customer.id, ["vehicles", "open_threads"], db
    )

    assert "## Customer Context" in block
    assert "Swift 2021" in block
    assert "brakes squeak" in block
    # an undeclared field is not rendered
    assert "whatsapp" not in block


async def test_assemble_context_new_customer_yields_minimal_block(db):
    customer = await _make_customer(db, email="nohistory@test.com")

    block = await context_service.assemble_context(
        customer.id, ["vehicles", "open_threads"], db
    )

    # a customer with no context row still gets a valid, non-empty block
    assert block.startswith("## Customer Context")
    assert "No prior context on file" in block


async def test_assemble_context_skips_a_declared_field_absent_from_facts(db):
    customer = await _make_customer(db, email="absent@test.com")
    await context_service.upsert_facts(customer.id, {"vehicles": ["Swift 2021"]}, db)

    block = await context_service.assemble_context(
        customer.id, ["vehicles", "open_threads"], db
    )

    assert "Swift 2021" in block
    # open_threads was declared but absent from facts — rendered as nothing
    assert "open_threads" not in block
