"""
Redis sliding-window rate limiter — BR-SEC-007, §6.13.

IP-based and user-based rate limiting as FastAPI dependencies.

Endpoint limits from §6.13:
  POST /auth/login               — 5 req / IP / minute
  POST /auth/register            — 3 req / IP / minute
  POST /auth/reset-password/request — per-email limit handled in auth_service
  POST /kyc/aadhaar/initiate     — 3 req / user / hour
  POST /kyc/vehicle/verify       — 5 req / user / hour
  POST /driver/kyc/aadhaar/initiate — 3 req / user / hour

Usage:
    @router.post("/login", dependencies=[Depends(rate_limit("login", 5, 60))])
    @router.post("/kyc/initiate", dependencies=[Depends(rate_limit_user("kyc_initiate", 3, 3600))])
"""

from __future__ import annotations

from fastapi import Depends, Request

from app.core.errors import AppException
from app.core.redis import redis_client


def rate_limit(key_prefix: str, max_requests: int, window_seconds: int):
    """Factory: returns an IP-based rate-limiting FastAPI dependency.

    Args:
        key_prefix:     logical name (e.g. "login", "register")
        max_requests:   max allowed in the window
        window_seconds: sliding window in seconds
    """

    async def _check(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        key = f"rate:{key_prefix}:{ip}"

        current = await redis_client.incr(key)
        if current == 1:
            await redis_client.expire(key, window_seconds)

        if current > max_requests:
            raise AppException(
                429, "RATE_LIMITED", "Too many requests. Please try again later."
            )

    return _check


def rate_limit_user(key_prefix: str, max_requests: int, window_seconds: int):
    """Factory: returns a per-user rate-limiting FastAPI dependency.

    Uses authenticated user.id as the key instead of IP.
    Requires get_current_user to have been resolved already
    (user injected into the route handler).

    §6.13: KYC endpoints are per-user rate limited:
      POST /kyc/aadhaar/initiate     — 3 req / user / hour
      POST /kyc/vehicle/verify       — 5 req / user / hour
      POST /driver/kyc/aadhaar/initiate — 3 req / user / hour
    """
    from app.dependencies.auth import get_current_user
    from app.models.user import User

    async def _check(user: User = Depends(get_current_user)) -> None:
        key = f"rate:{key_prefix}:user:{user.id}"

        current = await redis_client.incr(key)
        if current == 1:
            await redis_client.expire(key, window_seconds)

        if current > max_requests:
            raise AppException(
                429, "RATE_LIMITED", "Too many requests. Please try again later."
            )

    return _check
