"""
Auth service — all authentication business logic.

Implements BR-AUTH-001 through BR-AUTH-010.
All DB operations go through the service layer (ARCH-004).

Redis key layout:
  auth:lockout_count:{email}    — INT, auto-expire 15 min (BR-AUTH-004)
  auth:locked_until:{email}     — exists = locked,  TTL 15 min
  auth:refresh:{jti}            — user_id,           TTL 7 days
  auth:user_tokens:{user_id}    — SET of jti values  (for bulk invalidation)
  auth:email_otp:{email}        — 6-digit OTP,       TTL 10 min
  auth:reset_otp:{email}        — 6-digit OTP,       TTL 10 min
  rate:reset_pwd:{email}        — INT,               TTL 1 hour  (§6.13)
"""

from __future__ import annotations

import secrets
import uuid

import redis.asyncio as aioredis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppException
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import (
    AuthResult,
    ChangePasswordDTO,
    LoginDTO,
    RegisterDTO,
    ResetPasswordConfirmDTO,
    UserPublic,
)

# ── Constants ─────────────────────────────────────────────────────────

LOCKOUT_THRESHOLD = 5  # BR-AUTH-004
LOCKOUT_SECONDS = 900  # 15 minutes
OTP_EXPIRY_SECONDS = 600  # 10 minutes (BR-AUTH-009/010)
RESET_RATE_LIMIT = 3  # 3 per hour per email (§6.13)
RESET_RATE_WINDOW = 3600  # 1 hour

# ── Redis key templates ───────────────────────────────────────────────

_LOCKOUT_COUNT = "auth:lockout_count:{email}"
_LOCKED_UNTIL = "auth:locked_until:{email}"
_REFRESH_TOKEN = "auth:refresh:{jti}"
_USER_TOKENS = "auth:user_tokens:{user_id}"
_EMAIL_OTP = "auth:email_otp:{email}"
_RESET_OTP = "auth:reset_otp:{email}"
_RESET_RATE = "rate:reset_pwd:{email}"


# ── Helpers ───────────────────────────────────────────────────────────


def _generate_otp() -> str:
    """Generate a cryptographically-random 6-digit numeric OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def _build_auth_result(user: User, access_token: str) -> AuthResult:
    """Build an AuthResult from a User model instance and an access token."""
    return AuthResult(
        access_token=access_token,
        user=UserPublic.model_validate(user),
    )


def _issue_tokens(user: User) -> tuple[str, str, str]:
    """Create access + refresh JWT pair.  Returns (access_token, refresh_token, jti)."""
    jti = str(uuid.uuid4())
    access_token = create_access_token({"sub": str(user.id), "role": user.role})
    refresh_token = create_refresh_token({"sub": str(user.id), "jti": jti})
    return access_token, refresh_token, jti


async def _store_refresh_token(
    r: aioredis.Redis, user_id: int, jti: str
) -> None:
    """Persist refresh token metadata in Redis for validation + bulk revocation."""
    ttl = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    pipe = r.pipeline()
    pipe.setex(_REFRESH_TOKEN.format(jti=jti), ttl, str(user_id))
    pipe.sadd(_USER_TOKENS.format(user_id=user_id), jti)
    await pipe.execute()


async def _invalidate_all_tokens(user_id: int, r: aioredis.Redis) -> None:
    """Invalidate every refresh token for a user (BR-AUTH-006)."""
    tokens_key = _USER_TOKENS.format(user_id=user_id)
    jtis = await r.smembers(tokens_key)
    if jtis:
        pipe = r.pipeline()
        for jti in jtis:
            pipe.delete(_REFRESH_TOKEN.format(jti=jti))
        pipe.delete(tokens_key)
        await pipe.execute()


# ── Public API ────────────────────────────────────────────────────────


async def register_user(
    dto: RegisterDTO,
    db: AsyncSession,
    r: aioredis.Redis,
) -> tuple[AuthResult, str]:
    """Register a new customer account.

    BR-AUTH-001: email unique, case-insensitive.
    BR-AUTH-008: Only customers self-register.
    BR-AUTH-009: Generates email verification OTP (10 min, single-use).

    Returns (AuthResult, refresh_token_str).
    """
    # BR-AUTH-001: email uniqueness (case-insensitive)
    existing = await db.execute(
        select(User).where(func.lower(User.email) == dto.email.lower())
    )
    if existing.scalar_one_or_none() is not None:
        raise AppException(409, "EMAIL_EXISTS", "An account with this email already exists")

    user = User(
        name=dto.name,
        email=dto.email.lower(),
        phone=dto.phone,  # EncryptedString encrypts transparently
        password_hash=hash_password(dto.password),
        role="customer",  # BR-AUTH-008: only customers self-register
        kyc_status="pending",
        is_email_verified=False,
        status="active",
        must_change_password=False,
    )
    db.add(user)
    await db.flush()  # assigns user.id

    # BR-AUTH-009: email verification OTP
    otp = _generate_otp()
    await r.setex(_EMAIL_OTP.format(email=user.email), OTP_EXPIRY_SECONDS, otp)
    # TODO: Dispatch email via notification service (MOD-014)

    # Issue tokens
    access_token, refresh_token, jti = _issue_tokens(user)
    await _store_refresh_token(r, user.id, jti)

    await db.commit()
    await db.refresh(user)

    return _build_auth_result(user, access_token), refresh_token


async def login_user(
    dto: LoginDTO,
    db: AsyncSession,
    r: aioredis.Redis,
) -> tuple[AuthResult, str]:
    """Authenticate with email + password.

    BR-AUTH-004: 5 consecutive failed attempts → 15-min lockout.
    Lockout counter stored in Redis (BR-SEC-006).

    Returns (AuthResult, refresh_token_str).
    """
    email = dto.email.lower()

    # ── Check lockout ─────────────────────────────────────────────────
    locked_key = _LOCKED_UNTIL.format(email=email)
    if await r.exists(locked_key):
        ttl = await r.ttl(locked_key)
        raise AppException(
            423,
            "ACCOUNT_LOCKED",
            f"Account locked due to too many failed attempts. Try again in {ttl} seconds.",
        )

    # ── Find user ─────────────────────────────────────────────────────
    result = await db.execute(
        select(User).where(func.lower(User.email) == email)
    )
    user = result.scalar_one_or_none()

    if user is None or not verify_password(dto.password, user.password_hash):
        # Increment lockout counter
        count_key = _LOCKOUT_COUNT.format(email=email)
        count = await r.incr(count_key)
        if count == 1:
            await r.expire(count_key, LOCKOUT_SECONDS)

        if count >= LOCKOUT_THRESHOLD:
            # BR-AUTH-004: lock for exactly 15 minutes
            await r.setex(locked_key, LOCKOUT_SECONDS, "1")
            await r.delete(count_key)
            raise AppException(
                423,
                "ACCOUNT_LOCKED",
                "Account locked due to too many failed attempts. Try again in 15 minutes.",
            )
        raise AppException(401, "INVALID_CREDENTIALS", "Invalid email or password")

    # ── Active check ──────────────────────────────────────────────────
    if user.status != "active":
        raise AppException(403, "ACCOUNT_INACTIVE", "Account is deactivated")

    # ── Success — clear lockout counter ───────────────────────────────
    await r.delete(_LOCKOUT_COUNT.format(email=email))

    # ── Issue tokens ──────────────────────────────────────────────────
    access_token, refresh_token, jti = _issue_tokens(user)
    await _store_refresh_token(r, user.id, jti)

    return _build_auth_result(user, access_token), refresh_token


async def refresh_tokens(
    token: str,
    db: AsyncSession,
    r: aioredis.Redis,
) -> tuple[AuthResult, str]:
    """Rotate refresh token (BR-AUTH-005).

    Old token invalidated; new pair issued.
    A second call with the old token returns 401 (AC-AUTH-004).

    Returns (AuthResult, new_refresh_token_str).
    """
    payload = decode_token(token)
    if payload is None or payload.get("type") != "refresh":
        raise AppException(401, "INVALID_TOKEN", "Invalid or expired refresh token")

    jti = payload.get("jti")
    user_id = payload.get("sub")

    # Validate token still exists in Redis (not revoked)
    stored = await r.get(_REFRESH_TOKEN.format(jti=jti))
    if stored is None:
        raise AppException(401, "TOKEN_REVOKED", "Refresh token has been revoked")

    # Invalidate old token (rotation)
    await r.delete(_REFRESH_TOKEN.format(jti=jti))
    await r.srem(_USER_TOKENS.format(user_id=user_id), jti)

    # Load user
    user = await db.get(User, int(user_id))
    if user is None or user.status != "active":
        raise AppException(401, "UNAUTHORIZED", "User not found or inactive")

    # Issue new pair
    access_token, new_refresh, new_jti = _issue_tokens(user)
    await _store_refresh_token(r, user.id, new_jti)

    return _build_auth_result(user, access_token), new_refresh


async def logout_user(token: str, r: aioredis.Redis) -> None:
    """Invalidate the current refresh token (BR-AUTH-005).  Idempotent."""
    payload = decode_token(token)
    if payload is None:
        return  # Already invalid — idempotent

    jti = payload.get("jti")
    user_id = payload.get("sub")

    if jti:
        await r.delete(_REFRESH_TOKEN.format(jti=jti))
    if user_id and jti:
        await r.srem(_USER_TOKENS.format(user_id=user_id), jti)


async def verify_email(
    email: str,
    otp: str,
    db: AsyncSession,
    r: aioredis.Redis,
) -> None:
    """Verify email with OTP (BR-AUTH-009).  OTP valid 10 minutes, single-use."""
    key = _EMAIL_OTP.format(email=email.lower())
    stored_otp = await r.get(key)

    if stored_otp is None:
        raise AppException(400, "OTP_EXPIRED", "OTP has expired or was not requested")
    if stored_otp != otp:
        raise AppException(400, "OTP_INVALID", "Invalid OTP")

    # Mark email as verified
    result = await db.execute(
        select(User).where(func.lower(User.email) == email.lower())
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise AppException(404, "USER_NOT_FOUND", "User not found")

    user.is_email_verified = True
    await db.commit()

    # Single-use: delete OTP
    await r.delete(key)


async def request_password_reset(
    email: str,
    db: AsyncSession,
    r: aioredis.Redis,
) -> None:
    """Send password reset OTP (BR-AUTH-010).

    §6.13: 3 requests per email per hour.
    Always returns successfully to avoid leaking whether email exists.
    """
    email_lower = email.lower()

    # Per-email rate limit (§6.13: 3 per email per hour)
    rate_key = _RESET_RATE.format(email=email_lower)
    count = await r.incr(rate_key)
    if count == 1:
        await r.expire(rate_key, RESET_RATE_WINDOW)
    if count > RESET_RATE_LIMIT:
        raise AppException(
            429, "RATE_LIMITED", "Too many password reset requests. Try again later."
        )

    # Find user (silently skip if not found — never leak email existence)
    result = await db.execute(
        select(User).where(func.lower(User.email) == email_lower)
    )
    user = result.scalar_one_or_none()

    if user is not None:
        otp = _generate_otp()
        await r.setex(_RESET_OTP.format(email=email_lower), OTP_EXPIRY_SECONDS, otp)
        # TODO: Dispatch password reset email (MOD-014)


async def confirm_password_reset(
    dto: ResetPasswordConfirmDTO,
    db: AsyncSession,
    r: aioredis.Redis,
) -> None:
    """Confirm password reset with OTP (BR-AUTH-010).

    BR-AUTH-006: Invalidates all refresh tokens on password change.
    """
    email = dto.email.lower()
    key = _RESET_OTP.format(email=email)
    stored_otp = await r.get(key)

    if stored_otp is None:
        raise AppException(400, "OTP_EXPIRED", "OTP has expired or was not requested")
    if stored_otp != dto.otp:
        raise AppException(400, "OTP_INVALID", "Invalid OTP")

    result = await db.execute(
        select(User).where(func.lower(User.email) == email)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise AppException(404, "USER_NOT_FOUND", "User not found")

    user.password_hash = hash_password(dto.new_password)
    user.must_change_password = False
    await db.commit()

    # BR-AUTH-006: invalidate all refresh tokens on password change
    await _invalidate_all_tokens(user.id, r)

    # Single-use: delete OTP
    await r.delete(key)


async def change_password(
    dto: ChangePasswordDTO,
    user: User,
    db: AsyncSession,
    r: aioredis.Redis,
) -> None:
    """Change password (HDQ-024).

    Clears must_change_password flag (BR-AUTH-007).
    BR-AUTH-006: Invalidates all refresh tokens on password change.
    """
    if not verify_password(dto.current_password, user.password_hash):
        raise AppException(400, "WRONG_PASSWORD", "Current password is incorrect")

    user.password_hash = hash_password(dto.new_password)
    user.must_change_password = False
    await db.commit()

    # BR-AUTH-006: invalidate all refresh tokens
    await _invalidate_all_tokens(user.id, r)
