"""Shared pytest fixtures for the Torque backend test suite."""
import os
from unittest.mock import AsyncMock, MagicMock

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base  # importing the package registers all tables on Base.metadata

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://torqe:torqe@localhost:5432/torqe_test",
)


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """Session-scoped engine; builds the full schema once, drops it at the end.

    Uses DROP SCHEMA ... CASCADE rather than Base.metadata.drop_all because the
    schema contains mutually-dependent foreign keys (users <-> service_providers)
    that cannot be topologically sorted by SQLAlchemy's metadata-driven drop.
    """
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest_asyncio.fixture
async def db(test_engine):
    """A clean AsyncSession per test. Truncates all tables before yielding.

    Iterates ``tables.values()`` (unsorted) rather than ``sorted_tables``:
    the schema has a circular FK (users <-> service_providers) that cannot be
    topologically sorted, and ``TRUNCATE ... CASCADE`` makes order irrelevant.
    """
    async with test_engine.begin() as conn:
        for table in Base.metadata.tables.values():
            await conn.execute(
                text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE')
            )
    factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(db, fake_redis):
    """httpx AsyncClient bound to the FastAPI app, sharing the test db session."""
    from app.core.database import get_db
    from app.main import app

    async def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def mock_surepass(monkeypatch):
    """Patch Surepass integration calls with controllable async fakes."""
    rc_full = AsyncMock(return_value={
        "owner_name": "TEST OWNER",
        "make": "Maruti", "model": "Swift", "year_of_manufacture": 2021,
        "fuel_type": "petrol", "vehicle_class": "LMV",
        "rc_expiry_date": "2035-01-01",
    })
    aadhaar = AsyncMock(return_value={"consent_url": "https://mock", "session_id": "sess-test"})
    monkeypatch.setattr("app.integrations.surepass.get_rc_full", rc_full)
    monkeypatch.setattr("app.integrations.surepass.initiate_aadhaar_kyc", aadhaar)
    return {"get_rc_full": rc_full, "initiate_aadhaar_kyc": aadhaar}


@pytest.fixture
def mock_razorpay(monkeypatch):
    """Patch Razorpay integration calls with controllable fakes.

    ``razorpay_client.create_order`` is a synchronous function (called without
    ``await``), so it is mocked with a plain ``MagicMock``, not ``AsyncMock``.
    """
    create_order = MagicMock(return_value={"id": "order_testmock", "amount": 5000})
    monkeypatch.setattr("app.integrations.razorpay_client.create_order", create_order)
    return {"create_order": create_order}


@pytest.fixture
def mock_refund(monkeypatch):
    """Patch the Celery refund task so .delay() records calls instead of
    enqueueing to a real broker.

    Both the cancellation handlers (today) and cancellation_service (after the
    refactor) import refund_booking_fee lazily — `from app.jobs.payment_jobs
    import refund_booking_fee` inside the function body — so patching the
    module attribute is picked up at call time.
    """
    fake = MagicMock()
    monkeypatch.setattr("app.jobs.payment_jobs.refund_booking_fee", fake)
    return fake


@pytest.fixture
def fake_redis(monkeypatch):
    """In-memory async Redis fake, fresh per test.

    Patches every module-level `redis_client` reference: the source global in
    `app.core.redis` (which `get_redis()` returns), the direct import in
    `app.dependencies.rate_limit`, and the direct import in
    `app.routers.bookings` (which the create_booking handler passes through).
    """
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.core.redis.redis_client", fake)
    monkeypatch.setattr("app.dependencies.rate_limit.redis_client", fake)
    monkeypatch.setattr("app.routers.bookings.redis_client", fake)
    # The agent session store lazily builds its own connection from
    # settings.REDIS_URL; seed its module global so it uses the fake too.
    monkeypatch.setattr("app.agent.session_store._redis", fake)
    return fake


@pytest_asyncio.fixture
async def booking_factory(db):
    """Async factory: builds the FK object graph and returns a persisted Booking.

    Usage:  booking = await booking_factory(status="pending", version=1)
    """
    from datetime import datetime, timezone
    from decimal import Decimal

    from app.models.booking import Booking
    from app.models.provider import ServiceProvider
    from app.models.service import Service, ServiceCategory
    from app.models.user import User
    from app.models.vehicle import Vehicle

    _counter = {"n": 0}

    async def _make(status: str = "pending", version: int = 1) -> Booking:
        _counter["n"] += 1
        n = _counter["n"]

        customer = User(
            name=f"Cust {n}", email=f"cust{n}@test.com", phone=f"90000000{n:02d}",
            password_hash="x", role="customer", status="active", kyc_status="verified",
        )
        owner = User(
            name=f"Owner {n}", email=f"owner{n}@test.com", phone=f"91000000{n:02d}",
            password_hash="x", role="provider_owner", status="active",
        )
        db.add_all([customer, owner])
        await db.flush()

        provider = ServiceProvider(
            user_id=owner.id, business_name=f"Garage {n}",
            address="1 Test Rd", city="Mumbai",
        )
        category = ServiceCategory(name=f"Category {n}")
        db.add_all([provider, category])
        await db.flush()

        service = Service(
            provider_id=provider.id, category_id=category.id, name=f"Service {n}",
            price=Decimal("1000.00"), estimated_duration_mins=60,
        )
        vehicle = Vehicle(
            customer_id=customer.id, registration_number=f"MH01AB{n:04d}",
            make="Maruti", model_name="Swift", year=2021, rc_owner_name=f"Cust {n}",
            verification_source="digilocker", verification_status="verified",
        )
        db.add_all([service, vehicle])
        await db.flush()

        booking = Booking(
            customer_id=customer.id, provider_id=provider.id, vehicle_id=vehicle.id,
            service_id=service.id, status=status,
            scheduled_at=datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc),
            booking_fee=Decimal("50.00"), booking_fee_gst_amount=Decimal("9.00"),
            repair_cost=Decimal("1000.00"), repair_payment_status="pending",
            idempotency_key=f"idem-{n}", version=version,
        )
        db.add(booking)
        await db.flush()
        return booking

    return _make


@pytest_asyncio.fixture
async def prebooking_graph(db):
    """Builds customer + provider + service + vehicle for booking-intake tests.

    Returns an object with: customer (User), provider (ServiceProvider),
    service (Service), vehicle (Vehicle).

    Also seeds PlatformConfig rows required by the create_booking handler
    (booking_fee, booking_fee_gst_rate) so payment_service.snapshot_booking_fee_with_gst
    does not raise.
    """
    from datetime import datetime, timezone
    from decimal import Decimal
    from types import SimpleNamespace

    from app.models.admin import PlatformConfig
    from app.models.provider import ServiceProvider
    from app.models.service import Service, ServiceCategory
    from app.models.user import User
    from app.models.vehicle import Vehicle

    customer = User(
        name="Intake Cust", email="intakecust@test.com", phone="9800000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    owner = User(
        name="Intake Owner", email="intakeowner@test.com", phone="9810000001",
        password_hash="x", role="provider_owner", status="active",
    )
    db.add_all([customer, owner])
    await db.flush()

    provider = ServiceProvider(
        user_id=owner.id, business_name="Intake Garage",
        address="1 Test Rd", city="Mumbai", bay_count=2,
    )
    category = ServiceCategory(name="Intake Category")
    db.add_all([provider, category])
    await db.flush()

    service = Service(
        provider_id=provider.id, category_id=category.id, name="Oil Change",
        price=Decimal("1000.00"), estimated_duration_mins=60,
    )
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="MH01XX0001",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Intake Cust",
        verification_source="digilocker", verification_status="verified",
    )
    db.add_all([service, vehicle])
    await db.flush()

    # Seed PlatformConfig rows needed by payment_service.snapshot_booking_fee_with_gst
    db.add_all([
        PlatformConfig(key="booking_fee", value="50"),
        PlatformConfig(key="booking_fee_gst_rate", value="18"),
    ])
    await db.flush()

    return SimpleNamespace(
        customer=customer, provider=provider, service=service, vehicle=vehicle
    )


@pytest_asyncio.fixture
async def cancellation_graph(db):
    """Customer + admin + provider_owner (with provider_id) + provider/service/
    vehicle, plus an async make_booking() helper bound to this graph.

    Usage:  booking = await cancellation_graph.make_booking(status="confirmed")
    """
    from datetime import datetime, timezone
    from decimal import Decimal
    from types import SimpleNamespace

    from app.models.booking import Booking
    from app.models.provider import ServiceProvider
    from app.models.service import Service, ServiceCategory
    from app.models.user import User
    from app.models.vehicle import Vehicle

    customer = User(
        name="Cancel Cust", email="cancelcust@test.com", phone="9700000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    admin = User(
        name="Cancel Admin", email="canceladmin@test.com", phone="9700000002",
        password_hash="x", role="admin", status="active",
    )
    owner = User(
        name="Cancel Owner", email="cancelowner@test.com", phone="9700000003",
        password_hash="x", role="provider_owner", status="active",
    )
    db.add_all([customer, admin, owner])
    await db.flush()

    provider = ServiceProvider(
        user_id=owner.id, business_name="Cancel Garage",
        address="1 Test Rd", city="Mumbai",
    )
    category = ServiceCategory(name="Cancel Category")
    db.add_all([provider, category])
    await db.flush()

    owner.provider_id = provider.id  # so _verify_booking_provider passes
    service = Service(
        provider_id=provider.id, category_id=category.id, name="Oil Change",
        price=Decimal("1000.00"), estimated_duration_mins=60,
    )
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="MH01CC0001",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Cancel Cust",
        verification_source="digilocker", verification_status="verified",
    )
    db.add_all([service, vehicle])
    await db.flush()

    _counter = {"n": 0}

    async def make_booking(status: str = "confirmed", *, scheduled_at=None) -> Booking:
        _counter["n"] += 1
        booking = Booking(
            customer_id=customer.id, provider_id=provider.id, vehicle_id=vehicle.id,
            service_id=service.id, status=status,
            scheduled_at=scheduled_at
            or datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            booking_fee=Decimal("50.00"), booking_fee_gst_amount=Decimal("9.00"),
            repair_cost=Decimal("1000.00"), repair_payment_status="pending",
            idempotency_key=f"cancel-idem-{_counter['n']}", version=1,
        )
        db.add(booking)
        await db.flush()
        return booking

    return SimpleNamespace(
        customer=customer, admin=admin, owner=owner,
        provider=provider, service=service, vehicle=vehicle,
        make_booking=make_booking,
    )
