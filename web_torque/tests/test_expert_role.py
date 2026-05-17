"""Tests for the MOD-029 expert role + RBAC (SPECS §19.7, §2)."""
import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.user import User

_SECTION = "/api/v1/expert/section"


async def _make_user(db, role, email):
    """Persist a user of the given role.

    The kyc_status CHECK ties the column to the role: customer/driver must
    have a non-NULL kyc_status, every other role must have NULL.
    """
    kyc_status = "verified" if role in ("customer", "driver") else None
    user = User(
        name=f"{role} user", email=email, phone="9400000001",
        password_hash="x", role=role, status="active", kyc_status=kyc_status,
    )
    db.add(user)
    await db.flush()
    return user


@pytest_asyncio.fixture
async def act_as(client):
    """Helper: override get_current_user to act as a given user."""
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


async def test_expert_role_can_be_persisted(db):
    # AC: the expert role exists — the users.role CHECK admits it
    expert = await _make_user(db, "expert", "expert1@test.com")
    assert expert.id is not None
    assert expert.role == "expert"


async def test_expert_can_open_the_expert_section(act_as, db):
    expert = await _make_user(db, "expert", "expert2@test.com")
    resp = await act_as(expert).get(_SECTION)
    assert resp.status_code == 200
    assert resp.json()["role"] == "expert"


async def test_non_expert_roles_are_forbidden_on_expert_routes(act_as, db):
    # AC: non-expert roles get 403 on expert routes
    for i, role in enumerate(("customer", "admin", "provider_owner", "driver")):
        user = await _make_user(db, role, f"nonexpert{i}@test.com")
        resp = await act_as(user).get(_SECTION)
        assert resp.status_code == 403, f"{role} should be forbidden"


async def test_expert_section_requires_authentication(client):
    # No auth override — the route is protected
    resp = await client.get(_SECTION)
    assert resp.status_code in (401, 403)
