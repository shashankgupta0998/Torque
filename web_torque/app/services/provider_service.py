"""
Provider service — MOD-008.

Business logic for provider profile management, staff creation,
and pickup configuration.

BR-AUTH-007: Auto-generated passwords for staff accounts.
BR-AUTH-008: Provider staff created by the role directly above them.
BR-SLOT-004: bay_count set by Provider Owner only.
"""

from __future__ import annotations

import secrets
import string
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.core.security import hash_password
from app.models.provider import ServiceProvider
from app.models.user import User
from app.repositories import provider_repo


# ── Profile management ───────────────────────────────────────────────


async def get_provider_for_user(
    user: User,
    db: AsyncSession,
) -> ServiceProvider:
    """Get the provider associated with a user.

    Raises 404 if not found.
    """
    provider = await provider_repo.get_provider_for_user(db, user)
    if provider is None:
        raise AppException(
            404,
            "NOT_FOUND",
            "No provider profile associated with your account",
        )
    return provider


async def update_profile(
    provider: ServiceProvider,
    db: AsyncSession,
    **kwargs: object,
) -> ServiceProvider:
    """Update provider profile fields."""
    return await provider_repo.update_profile(db, provider, **kwargs)


async def update_working_hours(
    provider_id: int,
    working_hours: dict,
    db: AsyncSession,
) -> ServiceProvider:
    """Update provider working hours."""
    return await provider_repo.update_working_hours(db, provider_id, working_hours)


async def update_blocked_dates(
    provider_id: int,
    blocked_dates: list[str],
    db: AsyncSession,
) -> ServiceProvider:
    """Update provider blocked dates."""
    return await provider_repo.update_blocked_dates(db, provider_id, blocked_dates)


async def update_bay_count(
    provider_id: int,
    bay_count: int,
    db: AsyncSession,
) -> ServiceProvider:
    """Update provider bay count.

    BR-SLOT-004: bay_count set by Provider Owner only (enforced at router level).
    """
    return await provider_repo.update_bay_count(db, provider_id, bay_count)


async def toggle_pickup(
    provider: ServiceProvider,
    enabled: bool,
    insurance_accepted: bool,
    db: AsyncSession,
) -> ServiceProvider:
    """Enable/disable pickup for a provider.

    SPECS §12.2: pickup_enabled and insurance_declaration_at must be set
    before pickup delivery mode is available.
    """
    if enabled and not insurance_accepted:
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Insurance declaration must be accepted before enabling pickup",
        )

    provider.pickup_enabled = enabled
    if enabled and insurance_accepted and provider.insurance_declaration_at is None:
        provider.insurance_declaration_at = datetime.now(timezone.utc)

    if not enabled:
        # Keep insurance_declaration_at even when disabling
        pass

    await db.flush()
    return provider


# ── Staff management ─────────────────────────────────────────────────


def _generate_temp_password(length: int = 12) -> str:
    """Generate a temporary password meeting BR-AUTH-002 requirements.

    Min 8 chars, ≥1 number, ≥1 special character.
    """
    alphabet = string.ascii_letters + string.digits
    specials = "!@#$%^&*"

    # Ensure at least one digit and one special char
    password = [
        secrets.choice(string.digits),
        secrets.choice(specials),
    ]
    password += [secrets.choice(alphabet) for _ in range(length - 2)]
    # Shuffle to avoid predictable positions
    combined = list(password)
    secrets.SystemRandom().shuffle(combined)
    return "".join(combined)


async def create_staff_member(
    provider: ServiceProvider,
    name: str,
    email: str,
    phone: str,
    role: str,
    db: AsyncSession,
) -> tuple[User, str]:
    """Create a staff member (ops manager, pricing manager, or driver).

    BR-AUTH-007: Auto-generated passwords → must_change_password = True.
    BR-AUTH-008: Created by the role directly above them.

    Returns (user, temp_password) — temp password shown ONCE to the creator.
    """
    from sqlalchemy import select, func

    # Check email uniqueness (case-insensitive)
    result = await db.execute(
        select(User.id).where(func.lower(User.email) == email.lower())
    )
    if result.scalar_one_or_none() is not None:
        raise AppException(
            409,
            "CONFLICT",
            "A user with this email already exists",
        )

    # Validate role assignment hierarchy
    valid_roles = {
        "provider_pricing_manager",
        "provider_operations_manager",
        "driver",
    }
    if role not in valid_roles:
        raise AppException(
            422,
            "UNPROCESSABLE",
            f"Invalid staff role: {role}",
        )

    # Generate temporary password
    temp_password = _generate_temp_password()

    user = User(
        name=name,
        email=email.lower(),
        phone=phone,
        password_hash=hash_password(temp_password),
        role=role,
        provider_id=provider.id,
        must_change_password=True,  # BR-AUTH-007
        kyc_status="pending" if role == "driver" else None,
        status="active",
    )
    db.add(user)
    await db.flush()

    return user, temp_password
