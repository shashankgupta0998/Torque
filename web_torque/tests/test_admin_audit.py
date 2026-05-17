"""Tests for the admin_audit log-before-act context manager (ARCH-008 / BR-SEC-005)."""
import pytest
from sqlalchemy import select

from app.models.admin import AdminLog
from app.services import admin_audit


async def _make_admin(db):
    from app.models.user import User

    admin = User(
        name="Audit Admin", email="auditadmin@test.com", phone="9610000001",
        password_hash="x", role="admin", status="active",
    )
    db.add(admin)
    await db.flush()
    return admin


async def test_admin_action_success_writes_success_log(db):
    admin = await _make_admin(db)

    async with admin_audit.admin_action(
        db, admin_id=admin.id, action="test_action",
        entity_type="booking", entity_id=42, note="ok",
    ):
        pass  # the "work" succeeds

    rows = (await db.execute(select(AdminLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].result == "success"
    assert rows[0].action == "test_action"
    assert rows[0].entity_id == 42


async def test_admin_action_failure_writes_failed_log_and_reraises(db):
    admin = await _make_admin(db)

    with pytest.raises(ValueError):
        async with admin_audit.admin_action(
            db, admin_id=admin.id, action="test_action",
            entity_type="booking", entity_id=42, note="boom",
        ):
            raise ValueError("the work failed")

    # The failure must still leave a persisted 'failed' audit row (ARCH-008).
    rows = (await db.execute(select(AdminLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].result == "failed"


async def test_admin_action_yields_the_log_for_entity_id_backfill(db):
    admin = await _make_admin(db)

    async with admin_audit.admin_action(
        db, admin_id=admin.id, action="provider_create",
        entity_type="service_provider", entity_id=0, note="creating",
    ) as log:
        # Handlers that create a row backfill entity_id once the id is known.
        log.entity_id = 999

    rows = (await db.execute(select(AdminLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].entity_id == 999
    assert rows[0].result == "success"
