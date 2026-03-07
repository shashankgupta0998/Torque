"""
Vehicle document repository — MOD-023A / MOD-023B (TASK-V1.1-009)

DB queries for vehicle_documents table.
Used by:
  - Scraping pipeline (create/update on approval)
  - Vehicle Maintenance Agent (Type A → B → fallback lookup)
  - Admin portal (list/view/edit documents)

RULE-V1.1-008: Agent queries ONLY status='active' documents.
RULE-V1.1-004: Type A → Type B → graceful fallback hierarchy.
"""
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vehicle_document import VehicleDocument


async def get_by_id(db: AsyncSession, doc_id: int) -> VehicleDocument | None:
    """Get a vehicle document by ID."""
    result = await db.execute(
        select(VehicleDocument).where(VehicleDocument.id == doc_id)
    )
    return result.scalar_one_or_none()


async def find_type_a(
    db: AsyncSession,
    make: str,
    model: str,
    year: int,
    *,
    status: str = "active",
) -> VehicleDocument | None:
    """
    Find Type A document (specific: make + model + year).
    Returns None if not found.
    """
    result = await db.execute(
        select(VehicleDocument).where(
            and_(
                func.lower(VehicleDocument.make) == make.lower(),
                func.lower(VehicleDocument.model) == model.lower(),
                VehicleDocument.year == year,
                VehicleDocument.status == status,
            )
        )
    )
    return result.scalar_one_or_none()


async def find_type_b(
    db: AsyncSession,
    make: str,
    model: str,
    *,
    status: str = "active",
) -> VehicleDocument | None:
    """
    Find Type B document (general: make + model, year = NULL).
    Returns None if not found.
    """
    result = await db.execute(
        select(VehicleDocument).where(
            and_(
                func.lower(VehicleDocument.make) == make.lower(),
                func.lower(VehicleDocument.model) == model.lower(),
                VehicleDocument.year.is_(None),
                VehicleDocument.status == status,
            )
        )
    )
    return result.scalar_one_or_none()


async def resolve_document(
    db: AsyncSession,
    make: str,
    model: str,
    year: int | None,
) -> tuple[VehicleDocument | None, str]:
    """
    Vehicle document fallback hierarchy (Agent spec §3.3):
      1. Type A: make + model + year (specific)
      2. Type B: make + model, year = NULL (general)
      3. None (graceful fallback)

    Returns (document, resolution_type) where resolution_type is:
      "type_a" | "type_b" | "none"
    """
    # Step 1: Try Type A (specific)
    if year is not None:
        doc = await find_type_a(db, make, model, year)
        if doc:
            return doc, "type_a"

    # Step 2: Try Type B (general fallback)
    doc = await find_type_b(db, make, model)
    if doc:
        return doc, "type_b"

    # Step 3: No document found
    return None, "none"


async def list_documents(
    db: AsyncSession,
    *,
    status: str | None = None,
    make: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[VehicleDocument], int]:
    """
    List vehicle documents with optional filters + pagination.
    Returns (documents, total_count).
    """
    query = select(VehicleDocument)
    count_query = select(func.count()).select_from(VehicleDocument)

    if status:
        query = query.where(VehicleDocument.status == status)
        count_query = count_query.where(VehicleDocument.status == status)

    if make:
        query = query.where(func.lower(VehicleDocument.make) == make.lower())
        count_query = count_query.where(
            func.lower(VehicleDocument.make) == make.lower()
        )

    # Get total count
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Get paginated results
    result = await db.execute(
        query.order_by(VehicleDocument.make, VehicleDocument.model, VehicleDocument.year)
        .limit(limit)
        .offset(offset)
    )
    docs = list(result.scalars().all())

    return docs, total


async def find_by_identity(
    db: AsyncSession,
    make: str,
    model: str,
    year: int | None,
    fuel_type: str | None = None,
) -> VehicleDocument | None:
    """Find document by unique identity (make + model + year + fuel_type)."""
    conditions = [
        func.lower(VehicleDocument.make) == make.lower(),
        func.lower(VehicleDocument.model) == model.lower(),
    ]

    if year is not None:
        conditions.append(VehicleDocument.year == year)
    else:
        conditions.append(VehicleDocument.year.is_(None))

    if fuel_type:
        conditions.append(
            func.lower(VehicleDocument.fuel_type) == fuel_type.lower()
        )
    else:
        conditions.append(VehicleDocument.fuel_type.is_(None))

    result = await db.execute(
        select(VehicleDocument).where(and_(*conditions))
    )
    return result.scalar_one_or_none()
