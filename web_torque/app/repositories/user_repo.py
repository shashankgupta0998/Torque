"""
User repository — DB operations for User model.

ARCH-004: All DB queries go through the repository layer.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


async def get_by_id(db: AsyncSession, user_id: int) -> User | None:
    """Fetch a user by primary key."""
    return await db.get(User, user_id)


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    """Fetch a user by email (case-insensitive)."""
    result = await db.execute(
        select(User).where(func.lower(User.email) == email.lower())
    )
    return result.scalar_one_or_none()


async def create(
    db: AsyncSession,
    *,
    name: str,
    email: str,
    phone: str,
    password_hash: str,
    role: str,
    kyc_status: str | None = None,
    must_change_password: bool = False,
) -> User:
    """Create a new user (ARCH-004 compliant)."""
    user = User(
        name=name,
        email=email,
        phone=phone,
        password_hash=password_hash,
        role=role,
        kyc_status=kyc_status,
        must_change_password=must_change_password,
    )
    db.add(user)
    await db.flush()
    return user


async def update_profile(
    db: AsyncSession,
    user: User,
    **kwargs: object,
) -> User:
    """Update user profile fields.

    Only updates fields that are provided (non-None).
    """
    for key, value in kwargs.items():
        if value is not None and hasattr(user, key):
            setattr(user, key, value)
    await db.flush()
    return user
