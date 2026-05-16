"""Sentry error-tracking initialization.

A no-op when no DSN is configured (local dev, tests, CI). PII is never sent —
Torque handles sensitive customer data, so send_default_pii is always False.
"""
from __future__ import annotations

import sentry_sdk

from app.config import settings


def init_sentry(dsn: str | None = None) -> None:
    """Initialize Sentry if a DSN is available.

    Args:
        dsn: explicit DSN; when None, falls back to settings.SENTRY_DSN.
    """
    resolved = dsn if dsn is not None else settings.SENTRY_DSN
    if not resolved:
        return
    sentry_sdk.init(
        dsn=resolved,
        send_default_pii=False,
        traces_sample_rate=0.0,
    )
