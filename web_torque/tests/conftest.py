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
def fake_redis(monkeypatch):
    """In-memory async Redis fake, fresh per test.

    Patches every module-level `redis_client` reference: the source global in
    `app.core.redis` (which `get_redis()` returns) and the direct import in
    `app.dependencies.rate_limit`.
    """
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.core.redis.redis_client", fake)
    monkeypatch.setattr("app.dependencies.rate_limit.redis_client", fake)
    return fake
