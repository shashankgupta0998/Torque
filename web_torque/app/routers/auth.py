"""
Auth router — SPECS §4.3 + HDQ-024.

8 endpoints:
  POST /auth/register               — customer self-registration
  POST /auth/login                   — email + password authentication
  POST /auth/refresh                 — rotate refresh token (cookie-based)
  POST /auth/logout                  — invalidate refresh token
  POST /auth/verify-email            — verify email with OTP
  POST /auth/reset-password/request  — request password reset OTP
  POST /auth/reset-password/confirm  — confirm reset with OTP + new password
  POST /auth/change-password         — change password (HDQ-024)

Rate limits (§6.13):
  /auth/login    — 5 req / IP / min
  /auth/register — 3 req / IP / min
  /auth/reset-password/request — 3 req / email / hour (enforced in service)
"""

from __future__ import annotations

import redis.asyncio as aioredis
from fastapi import APIRouter, Cookie, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.database import get_db
from app.core.errors import AppException
from app.core.redis import get_redis
from app.dependencies.auth import get_current_user
from app.dependencies.rate_limit import rate_limit
from app.models.user import User
from app.schemas.auth import (
    AuthResult,
    ChangePasswordDTO,
    LoginDTO,
    RegisterDTO,
    ResetPasswordConfirmDTO,
    ResetPasswordRequestDTO,
    VerifyEmailDTO,
)
from app.schemas.common import SuccessResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])

_REFRESH_COOKIE = "refresh_token"
_COOKIE_MAX_AGE = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400


# ── Cookie helpers ────────────────────────────────────────────────────


def _set_refresh_cookie(response: Response, token: str) -> None:
    """Set HttpOnly refresh-token cookie (BR-AUTH-005)."""
    response.set_cookie(
        key=_REFRESH_COOKIE,
        value=token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=_COOKIE_MAX_AGE,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    """Clear the refresh-token cookie."""
    response.delete_cookie(key=_REFRESH_COOKIE, path="/api/v1/auth")


# ── POST /auth/register ──────────────────────────────────────────────


@router.post(
    "/register",
    response_model=AuthResult,
    status_code=201,
    dependencies=[Depends(rate_limit("register", 3, 60))],
)
async def register(
    dto: RegisterDTO,
    response: Response,
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> AuthResult:
    """Customer self-registration (BR-AUTH-008).

    Creates account with role='customer', kyc_status='pending'.
    Issues access + refresh tokens. Sends email verification OTP.
    """
    result, refresh_token = await auth_service.register_user(dto, db, r)
    _set_refresh_cookie(response, refresh_token)
    return result


# ── POST /auth/login ─────────────────────────────────────────────────


@router.post(
    "/login",
    response_model=AuthResult,
    dependencies=[Depends(rate_limit("login", 5, 60))],
)
async def login(
    dto: LoginDTO,
    response: Response,
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> AuthResult:
    """Authenticate with email + password.

    BR-AUTH-004: 5 failed attempts → 423 ACCOUNT_LOCKED (15 min).
    """
    result, refresh_token = await auth_service.login_user(dto, db, r)
    _set_refresh_cookie(response, refresh_token)
    return result


# ── POST /auth/refresh ───────────────────────────────────────────────


@router.post("/refresh", response_model=AuthResult)
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(None, alias=_REFRESH_COOKIE),
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> AuthResult:
    """Rotate refresh token (BR-AUTH-005).

    Old token invalidated; new pair issued.
    AC-AUTH-004: reusing the old token after rotation returns 401.
    """
    if not refresh_token:
        raise AppException(401, "UNAUTHORIZED", "No refresh token provided")

    result, new_refresh = await auth_service.refresh_tokens(refresh_token, db, r)
    _set_refresh_cookie(response, new_refresh)
    return result


# ── POST /auth/logout ────────────────────────────────────────────────


@router.post("/logout", response_model=SuccessResponse)
async def logout(
    response: Response,
    refresh_token: str | None = Cookie(None, alias=_REFRESH_COOKIE),
    _user: User = Depends(get_current_user),
    r: aioredis.Redis = Depends(get_redis),
) -> SuccessResponse:
    """Invalidate refresh token and clear cookie."""
    if refresh_token:
        await auth_service.logout_user(refresh_token, r)
    _clear_refresh_cookie(response)
    return SuccessResponse()


# ── POST /auth/verify-email ──────────────────────────────────────────


@router.post("/verify-email", response_model=SuccessResponse)
async def verify_email(
    dto: VerifyEmailDTO,
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> SuccessResponse:
    """Verify email with OTP (BR-AUTH-009).  OTP valid 10 min, single-use."""
    await auth_service.verify_email(dto.email, dto.otp, db, r)
    return SuccessResponse()


# ── POST /auth/reset-password/request ─────────────────────────────────


@router.post("/reset-password/request", response_model=SuccessResponse)
async def reset_password_request(
    dto: ResetPasswordRequestDTO,
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> SuccessResponse:
    """Request password reset OTP (BR-AUTH-010).

    Always returns 200 to avoid leaking whether the email exists.
    §6.13: 3 requests per email per hour (enforced in service).
    """
    await auth_service.request_password_reset(dto.email, db, r)
    return SuccessResponse()


# ── POST /auth/reset-password/confirm ─────────────────────────────────


@router.post("/reset-password/confirm", response_model=SuccessResponse)
async def reset_password_confirm(
    dto: ResetPasswordConfirmDTO,
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> SuccessResponse:
    """Confirm password reset with OTP + new password (BR-AUTH-010).

    BR-AUTH-006: invalidates all refresh tokens on password change.
    """
    await auth_service.confirm_password_reset(dto, db, r)
    return SuccessResponse()


# ── POST /auth/change-password (HDQ-024) ──────────────────────────────


@router.post("/change-password", response_model=SuccessResponse)
async def change_password(
    dto: ChangePasswordDTO,
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    r: aioredis.Redis = Depends(get_redis),
) -> SuccessResponse:
    """Change password (HDQ-024).

    Clears must_change_password flag (BR-AUTH-007).
    BR-AUTH-006: invalidates all refresh tokens on password change.
    Clears refresh cookie — user must re-authenticate.
    """
    await auth_service.change_password(dto, user, db, r)
    _clear_refresh_cookie(response)
    return SuccessResponse()
