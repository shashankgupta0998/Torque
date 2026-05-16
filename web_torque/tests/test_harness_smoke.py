"""Smoke tests proving the test harness is wired correctly."""
from sqlalchemy import text


async def test_health_endpoint_responds(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_database_fixture_is_usable(db):
    result = await db.execute(text("SELECT 1"))
    assert result.scalar() == 1
