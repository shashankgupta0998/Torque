"""
Admin portal router — MOD-016 + MOD-017 + MOD-019 + MOD-020 + MOD-023A, SPECS SS4.14.

Admin-only endpoints for monthly invoices, provider slabs, disputes,
provider management, booking management, platform config, audit trail,
reconciliation alerts, and vehicle data scrape queue.

BR-SEC-005: AdminLog written BEFORE action (log-before-act).
BR-PAY-009: Provider invoice_status reinstated on settle.

ARCH-001: RBAC via Depends() on every route.
ARCH-004: No DB queries in route handlers — all through repo layer.
ARCH-008: Admin mutations use log-before-act pattern.
"""

from __future__ import annotations

import math
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.core.security import hash_password
from app.dependencies.auth import get_current_user, require_role
from app.models.admin import AdminLog
from app.models.user import User
from app.repositories import admin_repo, booking_repo, provider_repo
from app.repositories import dispute_repo
from app.repositories import monthly_invoice_repo
from app.repositories import user_repo
from app.schemas.scrape import (
    ScrapeQueueActionDTO as _ScrapeQueueActionDTO,
    VehicleDocumentCreateDTO as _VehicleDocumentCreateDTO,
    VehicleDocumentUpdateDTO as _VehicleDocumentUpdateDTO,
)
from app.schemas.admin import (
    AdminBookingResponse,
    AdminLogResponse,
    BookingOverrideDTO,
    CreateDisputeDTO,
    CreateProviderDTO,
    DisputeMessageDTO,
    DisputeMessageResponse,
    DisputeResponse,
    ExtendGraceDTO,
    MonthlyInvoiceResponse,
    PlatformConfigResponse,
    ProviderListResponse,
    ProviderSlabDTO,
    ProviderSlabResponse,
    ReconciliationAlertResponse,
    ResolveAlertDTO,
    SettleInvoiceDTO,
    UpdateDisputeDTO,
    UpdateProviderDTO,
    UpsertConfigDTO,
)
from app.services.booking_state_machine import transition
from app.schemas.common import PaginatedResponse, PaginationMeta

router = APIRouter(tags=["Admin Portal"])


# ══════════════════════════════════════════════════════════════════════
# Monthly Invoices
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/invoices",
    response_model=PaginatedResponse,
)
async def list_monthly_invoices(
    status: Optional[str] = Query(None, description="Filter by status"),
    provider_id: Optional[int] = Query(None, description="Filter by provider"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/invoices -- list monthly invoices, filterable by status and provider_id.

    Bearer (admin). Returns PaginatedResponse with MonthlyInvoiceResponse items.
    """
    offset = (page - 1) * page_size

    invoices = await monthly_invoice_repo.get_all(
        db, status=status, provider_id=provider_id, limit=page_size, offset=offset
    )
    total = await monthly_invoice_repo.count_all(
        db, status=status, provider_id=provider_id
    )

    return PaginatedResponse(
        data=[MonthlyInvoiceResponse.model_validate(inv) for inv in invoices],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.put(
    "/admin/invoices/{invoice_id}/settle",
    response_model=MonthlyInvoiceResponse,
)
async def settle_monthly_invoice(
    invoice_id: int,
    body: SettleInvoiceDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/invoices/{id}/settle -- mark settled, reinstate provider.

    BR-SEC-005: AdminLog written BEFORE action.
    BR-PAY-009: Set provider.invoice_status back to 'good'.
    """
    invoice = await monthly_invoice_repo.get_or_404(db, invoice_id)

    if invoice.status == "settled":
        raise AppException(409, "CONFLICT", "Invoice is already settled")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="monthly_invoice_settle",
        entity_type="monthly_invoice",
        entity_id=invoice_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        # Settle the invoice
        invoice = await monthly_invoice_repo.settle(db, invoice, user.id)

        # BR-PAY-009: Reinstate provider invoice_status
        await provider_repo.reinstate_invoice_status(db, invoice.provider_id)

        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return MonthlyInvoiceResponse.model_validate(invoice)


@router.put(
    "/admin/invoices/{invoice_id}/extend-grace",
    response_model=MonthlyInvoiceResponse,
)
async def extend_invoice_grace(
    invoice_id: int,
    body: ExtendGraceDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/invoices/{id}/extend-grace -- extend due date with mandatory note.

    BR-SEC-005: AdminLog written BEFORE action.
    """
    invoice = await monthly_invoice_repo.get_or_404(db, invoice_id)

    if invoice.status == "settled":
        raise AppException(409, "CONFLICT", "Cannot extend grace on a settled invoice")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="monthly_invoice_extend_grace",
        entity_type="monthly_invoice",
        entity_id=invoice_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        invoice = await monthly_invoice_repo.extend_grace(
            db, invoice, body.new_due_date
        )
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return MonthlyInvoiceResponse.model_validate(invoice)


# ══════════════════════════════════════════════════════════════════════
# Provider Slabs
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/admin/providers/{provider_id}/slabs",
    response_model=list[ProviderSlabResponse],
)
async def replace_provider_slabs(
    provider_id: int,
    body: ProviderSlabDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """POST /admin/providers/{id}/slabs -- replace full slab structure.

    Bearer (admin). Deletes existing slabs, creates new ones.
    BR-SEC-005: AdminLog written BEFORE action.
    Returns list of slab dicts.
    """
    # Verify provider exists
    await provider_repo.get_or_404(db, provider_id)

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="replace_provider_slabs",
        entity_type="service_provider",
        entity_id=provider_id,
        note=f"Replacing slab structure with {len(body.slabs)} slabs",
        result="pending",
    )
    db.add(log)
    await db.flush()

    # Convert ProviderSlabDTO entries to the format expected by provider_repo
    slab_dicts = [
        {
            "bookings_from": entry.min_bookings,
            "bookings_to": entry.max_bookings,
            "fee_amount": entry.fee_per_booking,
        }
        for entry in body.slabs
    ]

    try:
        new_slabs = await provider_repo.replace_slabs(db, provider_id, slab_dicts)
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return [
        {
            "min_bookings": slab.bookings_from,
            "max_bookings": slab.bookings_to,
            "fee_per_booking": str(slab.fee_amount),
        }
        for slab in new_slabs
    ]


# ══════════════════════════════════════════════════════════════════════
# Disputes
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/disputes",
    response_model=DisputeResponse,
    status_code=201,
)
async def create_dispute(
    body: CreateDisputeDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /disputes -- create a dispute.

    Bearer (customer or provider_operations_manager).
    Validates booking exists.
    """
    # Only customer or provider_operations_manager can raise disputes
    allowed_roles = ("customer", "provider_operations_manager")
    if user.role not in allowed_roles:
        raise AppException(
            403, "FORBIDDEN", "Only customers or operations managers can raise disputes"
        )

    # Validate booking exists
    booking = await booking_repo.get_or_404(db, body.booking_id)

    dispute = await dispute_repo.create(
        db,
        booking_id=body.booking_id,
        raised_by_user_id=user.id,
        raised_by_role=user.role,
        description=body.description,
        status="open",
    )

    await db.commit()
    return DisputeResponse.model_validate(dispute)


@router.get(
    "/admin/disputes",
    response_model=PaginatedResponse,
)
async def list_disputes(
    status: Optional[str] = Query(None, description="Filter by status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/disputes -- list disputes filterable by status.

    Bearer (admin). Returns PaginatedResponse with DisputeResponse items.
    """
    offset = (page - 1) * page_size

    disputes = await dispute_repo.get_all(
        db, status=status, limit=page_size, offset=offset
    )
    total = await dispute_repo.count_all(db, status=status)

    return PaginatedResponse(
        data=[DisputeResponse.model_validate(d) for d in disputes],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.get(
    "/admin/disputes/{dispute_id}",
    response_model=DisputeResponse,
)
async def get_dispute_detail(
    dispute_id: int,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/disputes/{id} -- get dispute detail.

    Bearer (admin).
    """
    dispute = await dispute_repo.get_or_404(db, dispute_id)
    return DisputeResponse.model_validate(dispute)


@router.put(
    "/admin/disputes/{dispute_id}",
    response_model=DisputeResponse,
)
async def update_dispute(
    dispute_id: int,
    body: UpdateDisputeDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/disputes/{id} -- update status + resolution.

    Bearer (admin).
    BR-SEC-005: AdminLog written BEFORE action.
    """
    dispute = await dispute_repo.get_or_404(db, dispute_id)

    if dispute.status == "resolved":
        raise AppException(409, "CONFLICT", "Dispute is already resolved")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="dispute_status_update",
        entity_type="dispute",
        entity_id=dispute_id,
        note=f"Status change to {body.status}"
             + (f": {body.resolution}" if body.resolution else ""),
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        dispute = await dispute_repo.update_status(
            db,
            dispute,
            status=body.status,
            resolution=body.resolution,
            resolved_by=user.id if body.status == "resolved" else None,
        )
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return DisputeResponse.model_validate(dispute)


@router.post(
    "/admin/disputes/{dispute_id}/message",
    response_model=DisputeMessageResponse,
    status_code=201,
)
async def add_dispute_message(
    dispute_id: int,
    body: DisputeMessageDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /admin/disputes/{id}/message -- add a message to a dispute.

    Bearer (admin or the user who raised the dispute).
    """
    dispute = await dispute_repo.get_or_404(db, dispute_id)

    # Allow admin or the dispute creator
    if user.role != "admin" and user.id != dispute.raised_by_user_id:
        raise AppException(
            403,
            "FORBIDDEN",
            "Only admins or the dispute creator can add messages",
        )

    message = await dispute_repo.create_message(
        db,
        dispute_id=dispute_id,
        sender_id=user.id,
        sender_role=user.role,
        message=body.message,
    )
    await db.commit()

    return DisputeMessageResponse.model_validate(message)


# ══════════════════════════════════════════════════════════════════════
# Provider Management
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/admin/providers",
    response_model=ProviderListResponse,
    status_code=201,
)
async def create_provider(
    body: CreateProviderDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """POST /admin/providers -- create a provider account + user.

    Creates a User with role='provider_owner' and a temporary password,
    then creates a ServiceProvider linked to that user.
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    """
    # Check if email already exists
    existing = await user_repo.get_by_email(db, body.email)
    if existing:
        raise AppException(409, "CONFLICT", "A user with this email already exists")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="provider_create",
        entity_type="service_provider",
        entity_id=0,  # will be updated after creation
        note=f"Creating provider: {body.business_name} in {body.city}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        # Generate temporary password
        temp_password = secrets.token_urlsafe(12)

        # Create the owner user (ARCH-004: through repo layer)
        owner = await user_repo.create(
            db,
            name=body.business_name,
            email=body.email,
            phone=body.phone or "",
            password_hash=hash_password(temp_password),
            role="provider_owner",
            kyc_status=None,  # non-customer/driver role: NULL per CHECK constraint
            must_change_password=True,
        )

        # Create the service provider
        provider = await provider_repo.create(
            db,
            user_id=owner.id,
            business_name=body.business_name,
            address=body.address,
            city=body.city,
        )

        # Link user to provider
        owner.provider_id = provider.id
        await db.flush()

        # Update the log entity_id now that we have the provider
        log.entity_id = provider.id
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return ProviderListResponse.model_validate(provider)


@router.get(
    "/admin/providers",
    response_model=PaginatedResponse,
)
async def list_providers(
    city: Optional[str] = Query(None, description="Filter by city"),
    status: Optional[str] = Query(None, description="Filter by status"),
    invoice_status: Optional[str] = Query(None, description="Filter by invoice_status"),
    verification_status: Optional[str] = Query(
        None, description="Filter by verification_status"
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/providers -- list providers with filters.

    Bearer (admin). Returns PaginatedResponse with ProviderListResponse items.
    """
    offset = (page - 1) * page_size

    providers = await provider_repo.get_all(
        db,
        city=city,
        status=status,
        invoice_status=invoice_status,
        verification_status=verification_status,
        limit=page_size,
        offset=offset,
    )
    total = await provider_repo.count_all(
        db,
        city=city,
        status=status,
        invoice_status=invoice_status,
        verification_status=verification_status,
    )

    return PaginatedResponse(
        data=[ProviderListResponse.model_validate(p) for p in providers],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.put(
    "/admin/providers/{provider_id}",
    response_model=ProviderListResponse,
)
async def edit_provider(
    provider_id: int,
    body: UpdateProviderDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/providers/{id} -- edit provider profile/status.

    Bearer (admin).
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    """
    provider = await provider_repo.get_or_404(db, provider_id)

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="provider_update",
        entity_type="service_provider",
        entity_id=provider_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        # Build kwargs from body, excluding None values and the note field
        update_fields = body.model_dump(exclude={"note"}, exclude_none=True)
        provider = await provider_repo.update_profile(db, provider, **update_fields)

        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return ProviderListResponse.model_validate(provider)


# ══════════════════════════════════════════════════════════════════════
# Booking Management
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/bookings",
    response_model=PaginatedResponse,
)
async def list_bookings(
    status: Optional[str] = Query(None, description="Filter by status"),
    customer_id: Optional[int] = Query(None, description="Filter by customer"),
    provider_id: Optional[int] = Query(None, description="Filter by provider"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/bookings -- list all bookings platform-wide with filters.

    Bearer (admin). Returns PaginatedResponse with AdminBookingResponse items.
    """
    offset = (page - 1) * page_size

    bookings = await booking_repo.get_all_admin(
        db,
        status=status,
        customer_id=customer_id,
        provider_id=provider_id,
        limit=page_size,
        offset=offset,
    )
    total = await booking_repo.count_all_admin(
        db,
        status=status,
        customer_id=customer_id,
        provider_id=provider_id,
    )

    return PaginatedResponse(
        data=[AdminBookingResponse.model_validate(b) for b in bookings],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.put(
    "/admin/bookings/{booking_id}/status",
    response_model=AdminBookingResponse,
)
async def override_booking_status(
    booking_id: int,
    body: BookingOverrideDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/bookings/{id}/status -- override any non-terminal booking status.

    Terminal statuses (completed, cancelled) cannot be changed.
    Bearer (admin). Mandatory note via BookingOverrideDTO.
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    Uses booking state machine for the transition (ARCH-014).
    """
    booking = await booking_repo.get_or_404(db, booking_id)

    # Terminal states cannot be changed
    if booking.status in ("completed", "cancelled"):
        raise AppException(
            409, "CONFLICT", f"Booking is already {booking.status}; cannot override"
        )

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="booking_status_override",
        entity_type="booking",
        entity_id=booking_id,
        note=f"{booking.status} -> {body.status}: {body.note}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        # Use the booking state machine (ARCH-014, ARCH-013)
        updated = await transition(
            booking, body.status, "admin", user.id, db, note=body.note
        )
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return AdminBookingResponse.model_validate(updated)


# ══════════════════════════════════════════════════════════════════════
# Platform Config
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/config",
    response_model=list[PlatformConfigResponse],
)
async def list_config(
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/config -- list all PlatformConfig entries.

    Bearer (admin). No pagination (small dataset).
    """
    configs = await admin_repo.get_all_configs(db)
    return [PlatformConfigResponse.model_validate(c) for c in configs]


@router.put(
    "/admin/config",
    response_model=PlatformConfigResponse,
)
async def upsert_config(
    body: UpsertConfigDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/config -- upsert a config value by key.

    Bearer (admin).
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    Stores old value in note for audit trail.
    """
    # Fetch current value for audit trail
    existing = await admin_repo.get_by_key(db, body.key)
    old_value = existing.value if existing else "<new_key>"

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="config_upsert",
        entity_type="platform_config",
        entity_id=existing.id if existing else 0,
        note=f"key={body.key} old={old_value} new={body.value} | {body.note}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        config = await admin_repo.upsert_config(
            db, key=body.key, value=body.value, admin_id=user.id
        )

        # Update log entity_id if it was a new key
        if log.entity_id == 0:
            log.entity_id = config.id

        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return PlatformConfigResponse.model_validate(config)


# ══════════════════════════════════════════════════════════════════════
# Audit Trail
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/logs",
    response_model=PaginatedResponse,
)
async def list_admin_logs(
    entity_type: Optional[str] = Query(None, description="Filter by entity type"),
    entity_id: Optional[int] = Query(None, description="Filter by entity ID"),
    admin_id: Optional[int] = Query(None, description="Filter by admin user ID"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/logs -- admin activity logs with filters.

    Bearer (admin). Returns PaginatedResponse with AdminLogResponse items.
    """
    offset = (page - 1) * page_size

    logs = await admin_repo.get_admin_logs(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        admin_id=admin_id,
        limit=page_size,
        offset=offset,
    )
    total = await admin_repo.count_admin_logs(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        admin_id=admin_id,
    )

    return PaginatedResponse(
        data=[AdminLogResponse.model_validate(lg) for lg in logs],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


# ══════════════════════════════════════════════════════════════════════
# Reconciliation
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/reconciliation",
    response_model=PaginatedResponse,
)
async def list_reconciliation_alerts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/reconciliation -- open reconciliation alerts.

    Bearer (admin). Returns PaginatedResponse with ReconciliationAlertResponse items.
    """
    offset = (page - 1) * page_size

    alerts = await admin_repo.get_open_alerts(
        db, limit=page_size, offset=offset
    )
    total = await admin_repo.count_open_alerts(db)

    return PaginatedResponse(
        data=[ReconciliationAlertResponse.model_validate(a) for a in alerts],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.put(
    "/admin/reconciliation/{alert_id}/resolve",
    response_model=ReconciliationAlertResponse,
)
async def resolve_reconciliation_alert(
    alert_id: int,
    body: ResolveAlertDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/reconciliation/{id}/resolve -- resolve an alert with note.

    Bearer (admin).
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    """
    alert = await admin_repo.get_alert_or_404(db, alert_id)

    if alert.status == "resolved":
        raise AppException(409, "CONFLICT", "Alert is already resolved")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="reconciliation_resolve",
        entity_type="reconciliation_alert",
        entity_id=alert_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        alert = await admin_repo.resolve_alert(db, alert, body.note)
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return ReconciliationAlertResponse.model_validate(alert)


# ══════════════════════════════════════════════════════════════════════
# Vehicle Data Scrape Queue (MOD-023A)
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/scrape-queue",
    response_model=PaginatedResponse,
)
async def list_scrape_queue(
    status: Optional[str] = Query("pending", description="Filter by status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/scrape-queue — list scrape approval queue items.

    Bearer (admin). Returns pending items with diff data for review.
    """
    from app.repositories import scrape_repo as sr
    from app.schemas.scrape import ScrapeQueueItemResponse

    offset = (page - 1) * page_size

    items, total = await sr.get_queue_items(
        db, status=status, limit=page_size, offset=offset
    )

    # Enrich with source info
    data = []
    for item in items:
        resp = ScrapeQueueItemResponse.model_validate(item)
        # Eagerly load source if relationship not loaded
        if item.source_id:
            source = await sr.get_source_by_id(db, item.source_id)
            if source:
                resp.make = source.make
                resp.model = source.model
                resp.year = source.year
                resp.source_type = source.source_type
                resp.source_url = source.url
        data.append(resp)

    return PaginatedResponse(
        data=data,
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.get(
    "/admin/scrape-queue/{queue_id}",
    response_model=dict,
)
async def get_scrape_queue_item(
    queue_id: int,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/scrape-queue/{id} — get a single queue item with full diff.

    Bearer (admin).
    """
    from app.repositories import scrape_repo as sr
    from app.schemas.scrape import ScrapeQueueItemResponse

    item = await sr.get_queue_item_by_id(db, queue_id)
    if item is None:
        raise AppException(404, "NOT_FOUND", f"Queue item #{queue_id} not found")

    resp = ScrapeQueueItemResponse.model_validate(item)

    # Enrich with source info
    source = await sr.get_source_by_id(db, item.source_id)
    if source:
        resp.make = source.make
        resp.model = source.model
        resp.year = source.year
        resp.source_type = source.source_type
        resp.source_url = source.url

    return resp.model_dump()


@router.patch(
    "/admin/scrape-queue/{queue_id}",
    response_model=dict,
)
async def action_scrape_queue_item(
    queue_id: int,
    body: _ScrapeQueueActionDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PATCH /admin/scrape-queue/{id} — approve or reject a queue item.

    Bearer (admin).
    On approve: calls document_merger to atomically merge into vehicle_documents.
    On reject: marks item as rejected, fingerprint retained.
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    """
    from app.repositories import scrape_repo as sr
    from app.scraping.approval_queue import reject_item
    from app.scraping.document_merger import merge_approved_item

    item = await sr.get_queue_item_by_id(db, queue_id)
    if item is None:
        raise AppException(404, "NOT_FOUND", f"Queue item #{queue_id} not found")

    if item.status != "pending":
        raise AppException(409, "CONFLICT", f"Queue item is already {item.status}")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action=f"scrape_queue_{body.action}",
        entity_type="scrape_approval_queue",
        entity_id=queue_id,
        note=body.admin_notes or f"Action: {body.action}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        if body.action == "approve":
            doc = await merge_approved_item(
                db,
                item,
                admin_id=user.id,
                edited_data=body.edited_data,
            )
            log.result = "success"
            await db.commit()
            await db.refresh(doc)
            return {
                "success": True,
                "action": "approved",
                "vehicle_document_id": doc.id,
                "version": doc.version,
            }
        else:  # reject
            await reject_item(
                db,
                queue_id,
                admin_id=user.id,
                admin_notes=body.admin_notes,
            )
            log.result = "success"
            await db.commit()
            return {"success": True, "action": "rejected"}
    except Exception:
        log.result = "failed"
        await db.commit()
        raise


# ══════════════════════════════════════════════════════════════════════
# Vehicle Documents (MOD-023A — admin CRUD)
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/vehicle-documents",
    response_model=PaginatedResponse,
)
async def list_vehicle_documents(
    status: Optional[str] = Query(None, description="Filter by status"),
    make: Optional[str] = Query(None, description="Filter by make"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/vehicle-documents — list vehicle documents.

    Bearer (admin). Returns paginated list of vehicle documents.
    """
    from app.repositories import vehicle_doc_repo as vdr
    from app.schemas.scrape import VehicleDocumentResponse

    offset = (page - 1) * page_size
    docs, total = await vdr.list_documents(
        db, status=status, make=make, limit=page_size, offset=offset
    )

    return PaginatedResponse(
        data=[VehicleDocumentResponse.model_validate(d) for d in docs],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=math.ceil(total / page_size) if page_size else 0,
        ),
    )


@router.post(
    "/admin/vehicle-documents",
    response_model=dict,
    status_code=201,
)
async def create_vehicle_document(
    body: _VehicleDocumentCreateDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """POST /admin/vehicle-documents — manually create a vehicle document.

    Bearer (admin). Used for manual data entry.
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    """
    from app.repositories import vehicle_doc_repo as vdr
    from app.models.vehicle_document import VehicleDocument
    from app.schemas.scrape import VehicleDocumentResponse

    # Check for duplicates
    existing = await vdr.find_by_identity(db, body.make, body.model, body.year, body.fuel_type)
    if existing:
        raise AppException(
            409, "CONFLICT",
            f"Document already exists for {body.make} {body.model}"
            + (f" {body.year}" if body.year else ""),
        )

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="vehicle_document_create",
        entity_type="vehicle_document",
        entity_id=0,
        note=f"Creating doc for {body.make} {body.model} {body.year or 'general'}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        doc_type = "type_b" if body.year is None else "type_a"
        doc = VehicleDocument(
            make=body.make,
            model=body.model,
            year=body.year,
            fuel_type=body.fuel_type,
            doc_type=doc_type,
            content=body.content,
            status="active",
        )
        db.add(doc)
        await db.flush()
        await db.refresh(doc)

        log.entity_id = doc.id
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return VehicleDocumentResponse.model_validate(doc).model_dump()


@router.patch(
    "/admin/vehicle-documents/{doc_id}",
    response_model=dict,
)
async def update_vehicle_document(
    doc_id: int,
    body: _VehicleDocumentUpdateDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PATCH /admin/vehicle-documents/{id} — update a vehicle document.

    Bearer (admin). Used for inline editing of document content.
    BR-SEC-005: AdminLog written BEFORE action (log-before-act).
    """
    from app.repositories import vehicle_doc_repo as vdr
    from app.schemas.scrape import VehicleDocumentResponse

    doc = await vdr.get_by_id(db, doc_id)
    if doc is None:
        raise AppException(404, "NOT_FOUND", f"Vehicle document #{doc_id} not found")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="vehicle_document_update",
        entity_type="vehicle_document",
        entity_id=doc_id,
        note=f"Updating {doc.make} {doc.model} {doc.year or 'general'}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        if body.content is not None:
            doc.content = body.content
            doc.version = doc.version + 1
        if body.status is not None:
            doc.status = body.status

        await db.flush()
        await db.refresh(doc)

        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return VehicleDocumentResponse.model_validate(doc).model_dump()


# ══════════════════════════════════════════════════════════════════════
# Customer Memory (MOD-023B — admin read-only view)
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/admin/customers/{customer_id}/memory",
    response_model=list[dict],
)
async def get_customer_memory(
    customer_id: int,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/customers/{id}/memory — view a customer's memory summaries.

    Bearer (admin). Read-only. Memory summaries accumulate forever (RULE-V1.1-006).
    """
    from app.agent.memory_manager import load_memories

    # Verify customer exists
    customer = await db.get(User, customer_id)
    if customer is None or customer.role != "customer":
        raise AppException(404, "NOT_FOUND", "Customer not found")

    summaries = await load_memories(db, customer_id)
    return summaries
