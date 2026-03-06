"""
Analytics router — MOD-021, SPECS §4.14.

GET /admin/analytics — Dashboard metrics for admin portal.
ARCH-001: RBAC via Depends() — admin-only.
AC-SEC-001/002: customer/provider tokens → 403 FORBIDDEN.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies.auth import require_role
from app.models.user import User
from app.schemas.admin import AnalyticsDashboardResponse
from app.services import analytics_service

router = APIRouter(tags=["Analytics"])


@router.get(
    "/admin/analytics",
    response_model=AnalyticsDashboardResponse,
)
async def get_dashboard_analytics(
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/analytics — platform-wide dashboard KPIs.

    Bearer (admin only).
    AC-SEC-001: customer token → 403.
    AC-SEC-002: provider token → 403.
    Returns AnalyticsDashboardResponse with structured metrics.
    """
    metrics = await analytics_service.compute_dashboard_metrics(db)
    return {"data": metrics}
