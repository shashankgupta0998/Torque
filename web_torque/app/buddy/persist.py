"""Persist gathered buddy-conversation data — MOD-028 (SPECS §19.6).

On completion the buddy engine's gathered fields are written to their target
stores: `vehicle_usage` (the driving profile, now enriched by the buddy) and
`customer_context` (structured facts, ARCH-023).
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform import context_service
from app.buddy.conversation import CHECKLIST, BuddyState
from app.models.vehicle_usage import VehicleUsage


async def persist_buddy_data(
    state: BuddyState,
    vehicle_id: int,
    customer_id: int,
    db: AsyncSession,
) -> dict[str, int]:
    """Write whatever the conversation gathered to its target stores.

    Partial completion is fine — only the fields actually gathered are
    written. Caller commits. Returns a count of fields written per store.
    """
    vehicle_usage_fields: dict[str, str] = {}
    customer_context_fields: dict[str, str] = {}
    for field in CHECKLIST:
        if field.name not in state.gathered:
            continue
        value = state.gathered[field.name]
        if field.target == "vehicle_usage":
            vehicle_usage_fields[field.name] = value
        else:
            customer_context_fields[field.name] = value

    if vehicle_usage_fields:
        usage = await db.get(VehicleUsage, vehicle_id)
        if usage is not None:
            for key, value in vehicle_usage_fields.items():
                setattr(usage, key, value)
            usage.profile_source = "buddy_agent"
            await db.flush()

    if customer_context_fields:
        await context_service.upsert_facts(
            customer_id, customer_context_fields, db
        )

    return {
        "vehicle_usage": len(vehicle_usage_fields),
        "customer_context": len(customer_context_fields),
    }
