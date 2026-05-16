"""
X-Trace-Id middleware — injects a UUID trace ID on every request/response.

CLAUDE.md: app/middleware/trace_id.py
The trace ID is:
  1. Stored in a ContextVar (accessible by api_error() and AppException handler)
  2. Attached to request.state.trace_id (accessible in route handlers)
  3. Returned in the X-Trace-Id response header
"""

from __future__ import annotations

import uuid

import sentry_sdk
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.errors import trace_id_var


class TraceIdMiddleware(BaseHTTPMiddleware):
    """Inject a unique trace ID into every request/response cycle."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        tid = str(uuid.uuid4())
        trace_id_var.set(tid)
        request.state.trace_id = tid
        sentry_sdk.set_tag("trace_id", tid)

        response = await call_next(request)
        response.headers["X-Trace-Id"] = tid
        return response
