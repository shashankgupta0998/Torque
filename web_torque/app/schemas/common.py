"""
Shared Pydantic schemas — MOD-001 (Shared Types + Schemas).

ARCH-011: All API errors use { "error": { "code", "message", "trace_id" } } shape.
§4.1:     Success body: { "data": <payload>, "meta": { "page": 1, "total": 100 } }
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


# ── Error schemas (ARCH-011) ──────────────────────────────────────────


class ErrorDetail(BaseModel):
    """Inner error payload per ARCH-011."""

    code: str
    message: str
    trace_id: str


class ErrorResponse(BaseModel):
    """Standard error envelope."""

    error: ErrorDetail


# ── Success schemas ───────────────────────────────────────────────────


class SuccessResponse(BaseModel):
    """Generic success response for void-return endpoints."""

    success: bool = True


# ── Pagination (§4.1) ────────────────────────────────────────────────


class PaginationParams(BaseModel):
    """Query parameters for paginated endpoints.

    Usage as FastAPI dependency:
        @router.get("/items")
        async def list_items(pagination: PaginationParams = Depends()):
    """

    page: int = Field(1, ge=1, description="Page number (1-indexed)")
    page_size: int = Field(20, ge=1, le=100, description="Items per page (max 100)")

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


class PaginationMeta(BaseModel):
    """Pagination metadata in response."""

    page: int
    page_size: int
    total: int
    total_pages: int


class PaginatedResponse(BaseModel):
    """Paginated response wrapper per §4.1.

    Usage:
        return PaginatedResponse(
            data=[...],
            meta=PaginationMeta(page=1, page_size=20, total=100, total_pages=5),
        )
    """

    data: list[Any]
    meta: PaginationMeta
