"""Tests for security-related configuration validation."""
import pytest
from pydantic import ValidationError

from app.config import Settings

_VALID_ENCRYPTION_KEY = "dGVzdC1mZXJuZXQta2V5LXRlc3QtZmVybmV0LWtleS0xMjM0NTY="


def test_placeholder_jwt_secret_is_rejected():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ENCRYPTION_KEY=_VALID_ENCRYPTION_KEY,
            JWT_SECRET_KEY="change-me-in-production",
        )


def test_short_jwt_secret_is_rejected():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ENCRYPTION_KEY=_VALID_ENCRYPTION_KEY,
            JWT_SECRET_KEY="tooshort",
        )


def test_real_jwt_secret_is_accepted():
    s = Settings(
        _env_file=None,
        ENCRYPTION_KEY=_VALID_ENCRYPTION_KEY,
        JWT_SECRET_KEY="a-properly-long-real-secret-key-123456",
    )
    assert s.JWT_SECRET_KEY == "a-properly-long-real-secret-key-123456"


async def test_cors_does_not_allow_unknown_origin(client):
    resp = await client.options(
        "/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    allow_origin = resp.headers.get("access-control-allow-origin")
    assert allow_origin != "*"
    assert allow_origin != "https://evil.example.com"


async def test_cors_allows_a_configured_origin(client):
    resp = await client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
