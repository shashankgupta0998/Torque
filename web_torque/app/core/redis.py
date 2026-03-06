"""
Async Redis client — used for:
  - Login lockout counters (BR-AUTH-004, BR-SEC-006)
  - OTP storage (BR-AUTH-009, BR-AUTH-010)
  - Refresh token registry (BR-AUTH-005)
  - Rate limiting (BR-SEC-007)
"""

import redis.asyncio as redis

from app.config import settings

redis_client: redis.Redis = redis.from_url(
    settings.REDIS_URL,
    decode_responses=True,
)


async def get_redis() -> redis.Redis:
    """FastAPI dependency — returns the shared async Redis client."""
    return redis_client
