"""
Security utilities — SPECS §7.0 + §6.1.

- EncryptedString: AES-256 Fernet TypeDecorator for PII fields (BR-SEC-001)
- Password hashing: bcrypt cost factor 12 (BR-AUTH-003)
- JWT: access token (15-min) + refresh token (7-day) (BR-AUTH-005)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from cryptography.fernet import Fernet
from jose import JWTError, jwt
from sqlalchemy import LargeBinary, TypeDecorator

from app.config import settings

# ── Password hashing (BR-AUTH-003: bcrypt cost 12) ────────────────────


def hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt with cost factor 12."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against its bcrypt hash."""
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


# ── JWT tokens (BR-AUTH-005) ──────────────────────────────────────────


def create_access_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
) -> str:
    """Create a JWT access token with 15-minute default expiry."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
) -> str:
    """Create a JWT refresh token with 7-day default expiry."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict[str, Any] | None:
    """Decode and validate a JWT token. Returns payload or None if invalid/expired."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except JWTError:
        return None


# ── AES-256 EncryptedString (BR-SEC-001) ──────────────────────────────


class EncryptedString(TypeDecorator):
    """Transparent AES-256 (Fernet) encryption at the application layer.
    Stored as BYTEA in PostgreSQL. Decrypted automatically on load.
    Usage: column: Mapped[str] = mapped_column(EncryptedString)

    Encrypted fields:
      Users.phone, Bookings.pickup_address,
      CustomerKYC.verified_name, CustomerKYC.date_of_birth,
      Vehicles.rc_owner_name,
      DriverKYC.verified_name, DriverKYC.date_of_birth
    """

    impl = LargeBinary
    cache_ok = True

    def __init__(self):
        self._fernet = Fernet(settings.ENCRYPTION_KEY)  # 32-byte URL-safe base64 key
        super().__init__()

    def process_bind_param(self, value: str | None, dialect) -> bytes | None:
        if value is None:
            return None
        return self._fernet.encrypt(value.encode("utf-8"))

    def process_result_value(self, value: bytes | None, dialect) -> str | None:
        if value is None:
            return None
        return self._fernet.decrypt(value).decode("utf-8")
