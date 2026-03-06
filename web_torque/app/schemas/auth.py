"""
Auth DTOs — SPECS §4.3.

RegisterDTO, LoginDTO, AuthResult, UserPublic,
VerifyEmailDTO, ResetPasswordRequestDTO, ResetPasswordConfirmDTO,
ChangePasswordDTO (HDQ-024).

BR-AUTH-002: Password min 8 chars, >=1 number, >=1 special character.
ARCH-006:   password_hash is NEVER included in any response schema.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


def _validate_password(v: str) -> str:
    """BR-AUTH-002: min 8 chars, >=1 number, >=1 special character."""
    if not re.search(r"\d", v):
        raise ValueError("Password must contain at least 1 number")
    if not re.search(r"[^a-zA-Z0-9\s]", v):
        raise ValueError("Password must contain at least 1 special character")
    return v


# ── Request DTOs ──────────────────────────────────────────────────────


class RegisterDTO(BaseModel):
    """SPECS §4.3 — customer self-registration."""

    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=8)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password(v)


class LoginDTO(BaseModel):
    """SPECS §4.3 — email + password login."""

    email: EmailStr
    password: str


class VerifyEmailDTO(BaseModel):
    """BR-AUTH-009: email OTP verification."""

    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)


class ResetPasswordRequestDTO(BaseModel):
    """BR-AUTH-010: request password reset OTP."""

    email: EmailStr


class ResetPasswordConfirmDTO(BaseModel):
    """BR-AUTH-010: confirm reset with OTP + new password."""

    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password(v)


class ChangePasswordDTO(BaseModel):
    """HDQ-024: change password (clears must_change_password flag)."""

    current_password: str
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password(v)


# ── Response DTOs ─────────────────────────────────────────────────────


class UserPublic(BaseModel):
    """SPECS §4.3 — public user representation.
    password_hash is NEVER included (RULE-DB-005, ARCH-006).
    """

    id: int
    name: str
    email: str
    role: str
    status: str
    provider_id: Optional[int] = None
    kyc_status: Optional[str] = None
    must_change_password: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthResult(BaseModel):
    """SPECS §4.3 — returned on register, login, refresh.
    refresh_token delivered as HttpOnly cookie, not in body (BR-AUTH-005).
    """

    access_token: str
    token_type: str = "bearer"
    user: UserPublic
