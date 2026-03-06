"""
Service management router — MOD-009.

Provider-side CRUD for services. Public discovery is in providers.py (MOD-010).

ARCH-001: RBAC via Depends() on every route.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import require_role
from app.models.user import User
from app.repositories import service_repo
from app.schemas.service import (
    CreateServiceDTO,
    ServiceCategoryResponse,
    ServiceResponse,
    UpdateServiceDTO,
)
from app.services import provider_service

router = APIRouter(tags=["Services"])


# ── Service Categories (read-only for providers) ────────────────────


@router.get(
    "/provider/categories",
    response_model=list[ServiceCategoryResponse],
)
async def list_categories(
    user: User = Depends(
        require_role("provider_owner", "provider_pricing_manager", "provider_operations_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """GET /provider/categories — list active service categories.

    Provider staff can view categories to assign services.
    """
    categories = await service_repo.get_categories(db)
    return [ServiceCategoryResponse.model_validate(c) for c in categories]


# ── Service CRUD ─────────────────────────────────────────────────────


@router.get(
    "/provider/services",
    response_model=list[ServiceResponse],
)
async def list_provider_services(
    user: User = Depends(
        require_role("provider_owner", "provider_pricing_manager", "provider_operations_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """GET /provider/services — list all services for own provider."""
    provider = await provider_service.get_provider_for_user(user, db)
    services = await service_repo.get_provider_services(db, provider.id)
    return [ServiceResponse.model_validate(s) for s in services]


@router.post(
    "/provider/services",
    response_model=ServiceResponse,
    status_code=201,
)
async def create_service(
    body: CreateServiceDTO,
    user: User = Depends(require_role("provider_owner", "provider_pricing_manager")),
    db: AsyncSession = Depends(get_db),
):
    """POST /provider/services — create a new service.

    Only provider_owner and provider_pricing_manager can create services.
    HDQ-014: Service name must be unique per provider.
    """
    provider = await provider_service.get_provider_for_user(user, db)

    # Validate category exists
    category = await service_repo.get_category_by_id(db, body.category_id)
    if category is None or category.status != "active":
        raise AppException(404, "NOT_FOUND", "Service category not found or inactive")

    # HDQ-014: Check duplicate name
    if await service_repo.name_exists_for_provider(db, provider.id, body.name):
        raise AppException(409, "CONFLICT", "A service with this name already exists")

    service = await service_repo.create_service(
        db,
        provider_id=provider.id,
        category_id=body.category_id,
        name=body.name,
        description=body.description,
        price=body.price,
        estimated_duration_mins=body.estimated_duration_mins,
        vehicle_types=body.vehicle_types,
    )
    await db.commit()
    return ServiceResponse.model_validate(service)


@router.put(
    "/provider/services/{service_id}",
    response_model=ServiceResponse,
)
async def update_service(
    service_id: int,
    body: UpdateServiceDTO,
    user: User = Depends(require_role("provider_owner", "provider_pricing_manager")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/services/{id} — update a service.

    Only provider_owner and provider_pricing_manager can update services.
    """
    provider = await provider_service.get_provider_for_user(user, db)

    service = await service_repo.get_or_404(db, service_id)
    if service.provider_id != provider.id:
        raise AppException(403, "FORBIDDEN", "Service does not belong to your provider")

    updates = body.model_dump(exclude_unset=True)

    # Check name uniqueness if updating name
    if "name" in updates and updates["name"]:
        if await service_repo.name_exists_for_provider(
            db, provider.id, updates["name"], exclude_id=service_id
        ):
            raise AppException(
                409, "CONFLICT", "A service with this name already exists"
            )

    if updates:
        service = await service_repo.update_service(db, service, **updates)

    await db.commit()
    return ServiceResponse.model_validate(service)


@router.delete(
    "/provider/services/{service_id}",
)
async def deactivate_service(
    service_id: int,
    user: User = Depends(require_role("provider_owner", "provider_pricing_manager")),
    db: AsyncSession = Depends(get_db),
):
    """DELETE /provider/services/{id} — deactivate a service.

    Soft-delete by setting status to 'inactive'. Services with active
    bookings should not be deleted; they will remain visible for
    existing bookings but won't appear in new searches.
    """
    provider = await provider_service.get_provider_for_user(user, db)

    service = await service_repo.get_or_404(db, service_id)
    if service.provider_id != provider.id:
        raise AppException(403, "FORBIDDEN", "Service does not belong to your provider")

    if service.status == "inactive":
        raise AppException(409, "CONFLICT", "Service is already inactive")

    service = await service_repo.update_service(db, service, status="inactive")
    await db.commit()
    return {"success": True}
