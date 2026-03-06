"""
Standardised API error responses — ARCH-011.

Shape: { "error": { "code": str, "message": str, "trace_id": str } }

All API errors MUST use this shape.  Raise AppException from routes,
services, or dependencies — the handler in main.py converts it.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar

from fastapi import Request
from fastapi.responses import JSONResponse

# ── Trace-ID context (set by TraceIdMiddleware) ───────────────────────

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")


class AppException(Exception):
    """Raise inside routes / services / dependencies for structured error responses."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def api_error(status_code: int, code: str, message: str) -> JSONResponse:
    """Build a JSONResponse conforming to ARCH-011 error shape."""
    tid = trace_id_var.get() or str(uuid.uuid4())
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "trace_id": tid,
            }
        },
    )


async def app_exception_handler(_request: Request, exc: AppException) -> JSONResponse:
    """FastAPI exception handler — wired in main.py."""
    return api_error(exc.status_code, exc.code, exc.message)
