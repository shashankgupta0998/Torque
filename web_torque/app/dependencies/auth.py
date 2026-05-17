"""
Auth dependencies — SPECS §2, CLAUDE.md Pattern 2.

RBAC via FastAPI Depends() on every protected route (ARCH-001).
Never inside business logic or service layer.

Dependencies (composable chain):
  get_current_user          → decode JWT, load User from DB
  require_role(*roles)      → factory: checks user.role ∈ allowed_roles
  require_password_changed  → 403 PASSWORD_CHANGE_REQUIRED if must_change_password
  require_email_verified    → 403 EMAIL_NOT_VERIFIED if customer !is_email_verified
  require_kyc_verified      → 403 KYC_REQUIRED if customer kyc_status != 'verified'
  require_driver_kyc_cleared → 403 DRIVER_KYC_UNCLEARED if driver KYC not cleared
"""

from __future__ import annotations

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.core.security import decode_token
from app.models.driver_kyc import DriverKYC
from app.models.user import User

_bearer = HTTPBearer(auto_error=False)


# ── Core: extract + validate JWT → User ──────────────────────────────


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Decode Bearer token and return the authenticated User.

    Raises:
        401 UNAUTHORIZED     — missing / malformed token
        401 TOKEN_EXPIRED    — expired access token
        403 ACCOUNT_INACTIVE — user.status != 'active'
    """
    if credentials is None:
        raise AppException(401, "UNAUTHORIZED", "Missing authentication token")

    payload = decode_token(credentials.credentials)
    if payload is None:
        raise AppException(401, "TOKEN_EXPIRED", "Access token is invalid or expired")

    if payload.get("type") != "access":
        raise AppException(401, "UNAUTHORIZED", "Invalid token type")

    user_id = payload.get("sub")
    if user_id is None:
        raise AppException(401, "UNAUTHORIZED", "Malformed token payload")

    user = await db.get(User, int(user_id))
    if user is None:
        raise AppException(401, "UNAUTHORIZED", "User not found")

    if user.status != "active":
        raise AppException(403, "ACCOUNT_INACTIVE", "Account is deactivated")

    return user


# ── Role gate ─────────────────────────────────────────────────────────


def require_role(*allowed_roles: str):
    """Factory: returns a dependency that checks user.role ∈ allowed_roles.

    Usage:
        @router.get("/admin/stats", dependencies=[Depends(require_role("admin"))])
    """

    async def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise AppException(
                403, "FORBIDDEN", "Insufficient permissions for this action"
            )
        return user

    return _check


# MOD-029: the independent expert role (SPECS §19.7, ARCH-027)
require_expert = require_role("expert")


# ── Password-change gate (BR-AUTH-007) ────────────────────────────────


async def require_password_changed(
    user: User = Depends(get_current_user),
) -> User:
    """Block ALL actions for users with auto-generated passwords until changed.

    BR-AUTH-007: Auto-generated passwords (provider staff, drivers)
    → 403 PASSWORD_CHANGE_REQUIRED on first authenticated request.
    """
    if user.must_change_password:
        raise AppException(
            403,
            "PASSWORD_CHANGE_REQUIRED",
            "You must change your auto-generated password before proceeding",
        )
    return user


# ── Email verification gate (BR-AUTH-009) ─────────────────────────────


async def require_email_verified(
    user: User = Depends(require_password_changed),
) -> User:
    """BR-AUTH-009: email OTP verification required before customer's
    first feature access.

    Chains through require_password_changed so both gates are enforced.
    Only applies to customers — other roles are created by admins/owners
    and their email is considered pre-verified at creation time.

    Dev mode: When SUREPASS_API_KEY is empty (no external services configured),
    skip email verification to allow full E2E testing without email service.
    """
    from app.config import settings

    if user.role == "customer" and not user.is_email_verified:
        # Dev mode bypass — no external services configured
        if not settings.SUREPASS_API_KEY:
            return user
        raise AppException(
            403,
            "EMAIL_NOT_VERIFIED",
            "Email verification is required before accessing features",
        )
    return user


# ── Customer KYC gate ─────────────────────────────────────────────────


async def require_kyc_verified(
    user: User = Depends(require_email_verified),
) -> User:
    """SPECS §2: all customer routes except /auth/* and /kyc/*
    return 403 KYC_REQUIRED until users.kyc_status = 'verified'.

    Chains through require_email_verified → require_password_changed
    so all three gates are enforced in sequence.
    """
    if user.role == "customer" and user.kyc_status != "verified":
        raise AppException(
            403,
            "KYC_REQUIRED",
            "KYC verification is required to access this resource",
        )
    return user


# ── Driver KYC gate ───────────────────────────────────────────────────


async def require_driver_kyc_cleared(
    user: User = Depends(require_password_changed),
    db: AsyncSession = Depends(get_db),
) -> User:
    """SPECS §2: driver task routes and driver assignment endpoints
    require driver_kyc.overall_status = 'cleared'.

    Chains through require_password_changed so both gates are enforced.
    """
    if user.role != "driver":
        raise AppException(403, "FORBIDDEN", "Only drivers can access this resource")

    result = await db.execute(
        select(DriverKYC).where(DriverKYC.driver_id == user.id)
    )
    kyc = result.scalar_one_or_none()

    if kyc is None or kyc.overall_status != "cleared":
        raise AppException(
            403,
            "DRIVER_KYC_UNCLEARED",
            "Driver KYC must be cleared before accessing tasks",
        )
    return user
