"""
Torqe API — FastAPI application entry point.

Mounts middleware, exception handlers, and routers.
Run with: uvicorn app.main:app --reload
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.core.errors import AppException, app_exception_handler
from app.core.observability import init_sentry
from app.middleware.trace_id import TraceIdMiddleware
from app.routers.admin_portal import router as admin_portal_router
from app.routers.analytics import router as analytics_router
from app.routers.auth import router as auth_router
from app.routers.bookings import router as bookings_router
from app.routers.customers import router as customers_router
from app.routers.driver import router as driver_router
from app.routers.expert import router as expert_router
from app.routers.kyc import router as kyc_router
from app.routers.notifications import router as notifications_router
from app.routers.provider_portal import router as provider_portal_router
from app.routers.providers import router as providers_router
from app.routers.quote_requests import router as quote_requests_router
from app.routers.reviews import router as reviews_router
from app.routers.services import router as services_router
from app.routers.agent import router as agent_router
from app.routers.webhooks import router as webhooks_router

# ── Observability — initialize Sentry before the app is created ───────
init_sentry()

app = FastAPI(
    title="Torqe API",
    description="Multi-role vehicle service booking platform for India",
    version="1.0.0",
)

# ── Middleware (order matters — outermost executes first) ─────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TraceIdMiddleware)

# ── Exception handlers ────────────────────────────────────────────────

app.add_exception_handler(AppException, app_exception_handler)  # type: ignore[arg-type]

# ── Routers ───────────────────────────────────────────────────────────

app.include_router(admin_portal_router, prefix="/api/v1")
app.include_router(agent_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(bookings_router, prefix="/api/v1")
app.include_router(customers_router, prefix="/api/v1")
app.include_router(driver_router, prefix="/api/v1")
app.include_router(expert_router, prefix="/api/v1")
app.include_router(kyc_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(provider_portal_router, prefix="/api/v1")
app.include_router(providers_router, prefix="/api/v1")
app.include_router(quote_requests_router, prefix="/api/v1")
app.include_router(reviews_router, prefix="/api/v1")
app.include_router(services_router, prefix="/api/v1")
app.include_router(webhooks_router, prefix="/api/v1")


# ── Health check ──────────────────────────────────────────────────────


@app.get("/health")
async def health_check():
    """Liveness probe for load balancers / k8s."""
    return {"status": "ok"}
