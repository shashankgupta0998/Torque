"""Initial schema — all tables for Torqe v2.1

Creates all 22 tables per SPECS §7.1 with HDQ decisions applied:
  HDQ-002: users.kyc_status nullable + CHECK tied to role
  HDQ-003: users.deleted_at removed
  HDQ-004: service_providers.verification_status added
  HDQ-005: pickup_enabled + insurance_declaration_at in initial CREATE
  HDQ-006: Circular FK users.provider_id added via ALTER after both tables exist
  HDQ-008: bookings.completed_at added
  HDQ-010: UNIQUE on razorpay order ID columns
  HDQ-011: UNIQUE partial index on updated_quotes(booking_id) WHERE pending
  HDQ-012: service_categories.name UNIQUE
  HDQ-013: services.category_id NOT NULL
  HDQ-014: UNIQUE(provider_id, name) on services
  HDQ-015: services.updated_at added
  HDQ-016: invoice_number added to invoices + monthly_invoices
  HDQ-018: Redundant non-unique index on customer_kyc dropped
  HDQ-022: vehicles.updated_at added

Revision ID: 001
Revises: None
Create Date: 2026-03-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ══════════════════════════════════════════════════════════════════
    # 1. USERS — created WITHOUT provider_id FK (circular dep — HDQ-006)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.LargeBinary, nullable=False),  # EncryptedString → BYTEA
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("provider_id", sa.Integer, nullable=True),  # FK added via ALTER below
        sa.Column("kyc_status", sa.String(20), nullable=True, server_default="pending"),  # HDQ-002; default for customer/driver
        sa.Column("is_email_verified", sa.Boolean, server_default="false"),
        sa.Column("status", sa.String(20), server_default="active"),
        # HDQ-003: No deleted_at
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # CHECK constraints
        sa.CheckConstraint(
            "role IN ('customer','provider_owner','provider_pricing_manager',"
            "'provider_operations_manager','driver','admin')",
            name="ck_users_role",
        ),
        sa.CheckConstraint("status IN ('active','inactive')", name="ck_users_status"),
        # HDQ-002: kyc_status tied to role
        sa.CheckConstraint(
            "(role IN ('customer','driver') AND kyc_status IS NOT NULL AND "
            "kyc_status IN ('pending','verified','failed','flagged')) "
            "OR "
            "(role NOT IN ('customer','driver') AND kyc_status IS NULL)",
            name="ck_users_kyc_status_role",
        ),
    )
    op.execute("CREATE UNIQUE INDEX idx_users_email ON users(LOWER(email))")
    op.create_index("idx_users_role", "users", ["role"])

    # ══════════════════════════════════════════════════════════════════
    # 2. SERVICE PROVIDERS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "service_providers",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("business_name", sa.String(255), nullable=False),
        sa.Column("address", sa.String(500), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("photos", JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("working_hours", JSONB, nullable=True),
        sa.Column("blocked_dates", JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("contract_document_url", sa.String(500), nullable=True),
        sa.Column("gst_number", sa.String(20), nullable=True),
        sa.Column("bay_count", sa.Integer, nullable=False, server_default="1"),
        sa.Column("pickup_radius_km", sa.Integer, server_default="10"),
        # HDQ-005: included from §12 ALTER
        sa.Column("pickup_enabled", sa.Boolean, server_default="false"),
        sa.Column("insurance_declaration_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # Denormalised ranking signals
        sa.Column("ranking_score", sa.Float, server_default="0.0"),
        sa.Column("rating_score", sa.Numeric(3, 2), server_default="0.00"),
        sa.Column("review_count", sa.Integer, server_default="0"),
        sa.Column("acceptance_rate_30d", sa.Float, server_default="1.0"),
        sa.Column("cancellation_strikes_30d", sa.Integer, server_default="0"),
        sa.Column("flagged_for_review", sa.Boolean, server_default="false"),
        # HDQ-004: verification_status
        sa.Column("verification_status", sa.String(20), server_default="pending"),
        sa.Column("invoice_status", sa.String(20), server_default="active"),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # CHECKs
        sa.CheckConstraint(
            "verification_status IN ('pending','verified','rejected','suspended')",
            name="ck_providers_verification_status",
        ),
        sa.CheckConstraint("invoice_status IN ('active','suspended')", name="ck_providers_invoice_status"),
        sa.CheckConstraint("status IN ('active','inactive')", name="ck_providers_status"),
    )
    op.create_index("idx_providers_search", "service_providers", ["city", "status", "invoice_status"])
    op.execute(
        "CREATE INDEX idx_providers_ranking ON service_providers(ranking_score DESC) "
        "WHERE status = 'active' AND invoice_status = 'active'"
    )

    # ── HDQ-006: Now add the circular FK on users.provider_id ─────────
    op.create_foreign_key(
        "fk_users_provider_id",
        "users",
        "service_providers",
        ["provider_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # ══════════════════════════════════════════════════════════════════
    # 3. CUSTOMER KYC
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "customer_kyc",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("aadhaar_number_masked", sa.String(20), nullable=False),
        sa.Column("verified_name", sa.LargeBinary, nullable=False),  # EncryptedString
        sa.Column("date_of_birth", sa.LargeBinary, nullable=False),  # EncryptedString
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("verified_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("surepass_request_id", sa.String(100), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )
    # HDQ-018: Only the UNIQUE index (non-unique idx_customer_kyc_masked dropped)
    # HDQ-019: UNIQUE on aadhaar_number_masked only
    op.create_index("idx_customer_kyc_aadhaar", "customer_kyc", ["aadhaar_number_masked"], unique=True)

    # ══════════════════════════════════════════════════════════════════
    # 4. DRIVER KYC
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "driver_kyc",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("driver_id", sa.Integer, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        # Step 1: Aadhaar
        sa.Column("aadhaar_number_masked", sa.String(20), nullable=True),
        sa.Column("verified_name", sa.LargeBinary, nullable=True),  # EncryptedString
        sa.Column("date_of_birth", sa.LargeBinary, nullable=True),  # EncryptedString
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("aadhaar_verified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("aadhaar_surepass_request_id", sa.String(100), nullable=True),
        # Step 2: Driving Licence
        sa.Column("dl_number", sa.String(50), nullable=True),  # plain text (BR-DKYC-009)
        sa.Column("dl_valid_until", sa.Date, nullable=True),
        sa.Column("dl_vehicle_classes", JSONB, nullable=True),
        sa.Column("dl_verified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # Step 3: Police Verification
        sa.Column("police_verification_status", sa.String(20), server_default="not_submitted"),
        sa.Column("police_verification_document_url", sa.String(500), nullable=True),
        sa.Column("police_cleared_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("police_cleared_by", sa.Integer, sa.ForeignKey("users.id"), nullable=True),
        # Overall
        sa.Column("overall_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("rejection_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # CHECKs
        sa.CheckConstraint(
            "police_verification_status IN ('not_submitted','submitted','cleared','failed')",
            name="ck_driver_kyc_police_status",
        ),
        sa.CheckConstraint(
            "overall_status IN ('pending','aadhaar_verified','dl_verified','submitted','cleared','rejected')",
            name="ck_driver_kyc_overall_status",
        ),
    )
    op.create_index("idx_driver_kyc_driver", "driver_kyc", ["driver_id"], unique=True)
    op.create_index("idx_driver_kyc_status", "driver_kyc", ["overall_status"])

    # ══════════════════════════════════════════════════════════════════
    # 5. VEHICLES  (HDQ-022: updated_at added)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("registration_number", sa.String(20), nullable=False),
        sa.Column("make", sa.String(100), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("fuel_type", sa.String(20), nullable=True),
        sa.Column("vehicle_type", sa.String(20), nullable=True),
        sa.Column("rc_owner_name", sa.LargeBinary, nullable=False),  # EncryptedString
        sa.Column("verification_source", sa.String(20), server_default="digilocker"),
        sa.Column("verification_status", sa.String(20), server_default="verified"),
        sa.Column("rc_expiry_date", sa.Date, nullable=True),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),  # HDQ-022
        sa.CheckConstraint("fuel_type IN ('petrol','diesel','electric','cng')", name="ck_vehicles_fuel_type"),
        sa.CheckConstraint("vehicle_type IN ('car','two_wheeler')", name="ck_vehicles_vehicle_type"),
        sa.CheckConstraint("status IN ('active','deleted')", name="ck_vehicles_status"),
    )
    op.create_index("idx_vehicles_reg_number", "vehicles", ["registration_number"], unique=True)
    op.create_index("idx_vehicles_customer_status", "vehicles", ["customer_id", "status"])

    # ══════════════════════════════════════════════════════════════════
    # 6. SERVICE CATEGORIES  (HDQ-012: name UNIQUE)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "service_categories",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),  # HDQ-012
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("status IN ('active','inactive')", name="ck_service_categories_status"),
    )

    # ══════════════════════════════════════════════════════════════════
    # 7. SERVICES  (HDQ-013/014/015)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "services",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id"), nullable=False),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("service_categories.id"), nullable=False),  # HDQ-013
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("estimated_duration_mins", sa.Integer, nullable=False),
        sa.Column("vehicle_types", sa.String(20), nullable=True),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),  # HDQ-015
        sa.CheckConstraint("vehicle_types IN ('car','two_wheeler','both')", name="ck_services_vehicle_types"),
        sa.CheckConstraint("status IN ('active','inactive')", name="ck_services_status"),
        sa.UniqueConstraint("provider_id", "name", name="uq_services_provider_name"),  # HDQ-014
    )
    op.create_index("idx_services_provider", "services", ["provider_id", "status"])

    # ══════════════════════════════════════════════════════════════════
    # 8. PROVIDER SLABS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "provider_slabs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id"), nullable=False),
        sa.Column("bookings_from", sa.Integer, nullable=False),
        sa.Column("bookings_to", sa.Integer, nullable=True),
        sa.Column("fee_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )
    op.create_index("idx_provider_slabs_provider", "provider_slabs", ["provider_id"])

    # ══════════════════════════════════════════════════════════════════
    # 9. BOOKINGS  (HDQ-008/009/010)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "bookings",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vehicle_id", sa.Integer, sa.ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("service_id", sa.Integer, sa.ForeignKey("services.id"), nullable=True),
        sa.Column("booking_type", sa.String(20), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("delivery_mode", sa.String(20), nullable=True),
        sa.Column("pickup_address", sa.LargeBinary, nullable=True),  # EncryptedString
        sa.Column("pickup_time", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("scheduled_at", sa.TIMESTAMP(timezone=True), nullable=False),
        # Financials
        sa.Column("booking_fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("booking_fee_gst_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("repair_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("repair_payment_mode", sa.String(20), nullable=True),
        sa.Column("repair_payment_status", sa.String(20), server_default="pending"),  # HDQ-009
        sa.Column("booking_fee_refunded", sa.Boolean, server_default="false"),
        # HDQ-010: UNIQUE on both razorpay order IDs
        sa.Column("booking_fee_razorpay_order_id", sa.String(100), nullable=True, unique=True),
        sa.Column("repair_cost_razorpay_order_id", sa.String(100), nullable=True, unique=True),
        # Concurrency + idempotency
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        # Driver assignment (pickup flow)
        sa.Column("driver_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("driver_reminder_sent", sa.Boolean, server_default="false"),
        sa.Column("cancellation_reason", sa.Text, nullable=True),
        sa.Column("cancelled_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # HDQ-008: completed_at for BR-REV-005 spam detection
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # CHECKs
        sa.CheckConstraint("booking_type IN ('standard','custom')", name="ck_bookings_booking_type"),
        sa.CheckConstraint(
            "status IN ('pending','confirmed','in_progress',"
            "'awaiting_approval','ready','completed','cancelled')",
            name="ck_bookings_status",
        ),
        sa.CheckConstraint("delivery_mode IN ('self_dropoff','pickup')", name="ck_bookings_delivery_mode"),
        sa.CheckConstraint("repair_payment_mode IN ('online','at_garage')", name="ck_bookings_repair_payment_mode"),
        sa.CheckConstraint("repair_payment_status IN ('pending','paid')", name="ck_bookings_repair_payment_status"),
    )
    op.create_index("idx_bookings_idempotency", "bookings", ["idempotency_key"], unique=True)
    op.create_index("idx_bookings_provider_status", "bookings", ["provider_id", "status", "scheduled_at"])
    op.create_index("idx_bookings_customer_status", "bookings", ["customer_id", "status"])
    op.create_index("idx_bookings_scheduled_status", "bookings", ["scheduled_at", "status"])
    op.execute(
        "CREATE INDEX idx_bookings_slot_lookup ON bookings(provider_id, scheduled_at, status) "
        "WHERE status != 'cancelled'"
    )

    # ══════════════════════════════════════════════════════════════════
    # 10. BOOKING STATUS HISTORY  (append-only — RULE-DB-007)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "booking_status_history",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("from_status", sa.String(30), nullable=True),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_role", sa.String(50), nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )
    op.create_index("idx_booking_status_history_booking", "booking_status_history", ["booking_id", "created_at"])

    # ══════════════════════════════════════════════════════════════════
    # 11. CANCELLATION REQUESTS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "cancellation_requests",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("admin_note", sa.Text, nullable=True),
        sa.Column("reviewed_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("status IN ('pending','approved','rejected')", name="ck_cancellation_requests_status"),
    )
    op.create_index("idx_cancellation_requests_booking", "cancellation_requests", ["booking_id"])
    op.create_index("idx_cancellation_requests_provider", "cancellation_requests", ["provider_id", "status"])

    # ══════════════════════════════════════════════════════════════════
    # 12. PAYMENT EVENTS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "payment_events",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("gateway_event_id", sa.String(100), nullable=False, unique=True),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("processed_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("raw_payload", JSONB, nullable=False),
    )
    op.create_index("idx_payment_events_gateway", "payment_events", ["gateway_event_id"], unique=True)
    op.create_index("idx_payment_events_booking", "payment_events", ["booking_id"])

    # ══════════════════════════════════════════════════════════════════
    # 13. RECONCILIATION ALERTS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "reconciliation_alerts",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("alert_type", sa.String(50), nullable=False),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("gateway_ref", sa.String(100), nullable=True),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("status", sa.String(20), server_default="open"),
        sa.Column("resolved_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("status IN ('open','resolved')", name="ck_reconciliation_alerts_status"),
    )
    op.create_index("idx_reconciliation_alerts_status", "reconciliation_alerts", ["status", "created_at"])

    # ══════════════════════════════════════════════════════════════════
    # 14. UPDATED QUOTES  (HDQ-011: partial unique index)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "updated_quotes",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id"), nullable=False),
        sa.Column("issue_description", sa.Text, nullable=False),
        sa.Column("extra_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("sent_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("responded_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("extra_cost > 0", name="ck_updated_quotes_extra_cost"),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected','expired')",
            name="ck_updated_quotes_status",
        ),
    )
    op.create_index("idx_updated_quotes_booking_status", "updated_quotes", ["booking_id", "status"])
    op.execute(
        "CREATE INDEX idx_updated_quotes_expiry ON updated_quotes(expires_at, status) "
        "WHERE status = 'pending'"
    )
    # HDQ-011: enforce only one active updated quote per booking at DB level
    op.execute(
        "CREATE UNIQUE INDEX idx_updated_quotes_one_pending ON updated_quotes(booking_id) "
        "WHERE status = 'pending'"
    )

    # ══════════════════════════════════════════════════════════════════
    # 15. QUOTE REQUESTS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "quote_requests",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id"), nullable=False),
        sa.Column("vehicle_id", sa.Integer, sa.ForeignKey("vehicles.id"), nullable=False),
        sa.Column("problem_description", sa.Text, nullable=False),
        sa.Column("attachment_urls", JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("preferred_date", sa.Date, nullable=False),
        sa.Column("preferred_time", sa.Time, nullable=False),
        sa.Column("delivery_mode", sa.String(20), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("quoted_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("quoted_duration_mins", sa.Integer, nullable=True),
        sa.Column("quote_sent_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("responded_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("length(problem_description) <= 1000", name="ck_quote_requests_description_length"),
        sa.CheckConstraint("delivery_mode IN ('self_dropoff','pickup')", name="ck_quote_requests_delivery_mode"),
        sa.CheckConstraint(
            "status IN ('pending','quote_sent','approved','declined','expired')",
            name="ck_quote_requests_status",
        ),
    )
    op.create_index("idx_quote_requests_vehicle_status", "quote_requests", ["vehicle_id", "status"])
    op.create_index("idx_quote_requests_provider", "quote_requests", ["provider_id", "status"])
    op.execute(
        "CREATE INDEX idx_quote_requests_expiry ON quote_requests(expires_at, status) "
        "WHERE status IN ('pending','quote_sent')"
    )

    # ══════════════════════════════════════════════════════════════════
    # 16. DRIVER TASKS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "driver_tasks",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("driver_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="assigned"),
        sa.Column("assigned_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('assigned','en_route_to_customer','vehicle_picked_up',"
            "'delivered_to_garage','en_route_return','returned_to_customer')",
            name="ck_driver_tasks_status",
        ),
    )
    op.create_index("idx_driver_tasks_booking", "driver_tasks", ["booking_id"], unique=True)
    op.create_index("idx_driver_tasks_driver_status", "driver_tasks", ["driver_id", "status"])

    # ══════════════════════════════════════════════════════════════════
    # 17. INVOICES  (HDQ-016: invoice_number added)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("invoice_number", sa.String(50), nullable=False, unique=True),  # HDQ-016
        sa.Column("repair_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("booking_fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("booking_fee_gst_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("additional_issue_note", sa.Text, nullable=True),
        sa.Column("payment_mode", sa.String(20), nullable=True),
        sa.Column("issued_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("paid_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint("payment_mode IN ('online','at_garage')", name="ck_invoices_payment_mode"),
    )

    # ══════════════════════════════════════════════════════════════════
    # 18. MONTHLY INVOICES  (HDQ-016: invoice_number added)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "monthly_invoices",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("provider_id", sa.Integer, sa.ForeignKey("service_providers.id"), nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("total_bookings", sa.Integer, nullable=False, server_default="0"),
        sa.Column("slab_applied", JSONB, nullable=True),
        sa.Column("invoice_number", sa.String(50), nullable=False, unique=True),  # HDQ-016
        sa.Column("invoice_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("gst_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("total_amount_with_gst", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("grace_extended_until", sa.Date, nullable=True),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("settled_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("month >= 1 AND month <= 12", name="ck_monthly_invoices_month"),
        sa.CheckConstraint(
            "status IN ('pending','settled','overdue','suspended')",
            name="ck_monthly_invoices_status",
        ),
        sa.UniqueConstraint("provider_id", "month", "year", name="uq_monthly_invoices_provider_period"),
    )
    op.create_index("idx_monthly_invoices_status_due", "monthly_invoices", ["status", "due_date"])

    # ══════════════════════════════════════════════════════════════════
    # 19. REVIEWS
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id"), nullable=False),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reviewee_type", sa.String(20), nullable=False),
        sa.Column("reviewee_id", sa.Integer, nullable=False),
        sa.Column("rating", sa.Integer, nullable=False),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), server_default="published"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("reviewee_type IN ('provider','driver')", name="ck_reviews_reviewee_type"),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_reviews_rating"),
        sa.CheckConstraint("status IN ('published','flagged','removed')", name="ck_reviews_status"),
        sa.UniqueConstraint("booking_id", "reviewee_type", "reviewee_id", name="uq_reviews_booking_reviewee"),
    )
    op.create_index("idx_reviews_reviewee", "reviews", ["reviewee_type", "reviewee_id", "status"])

    # ══════════════════════════════════════════════════════════════════
    # 20. DISPUTES
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "disputes",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id"), nullable=False),
        sa.Column("raised_by_user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("raised_by_role", sa.String(50), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("status", sa.String(30), server_default="open"),
        sa.Column("resolution", sa.Text, nullable=True),
        sa.Column("resolved_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("resolved_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open','under_review','resolved')", name="ck_disputes_status"),
    )
    op.create_index("idx_disputes_booking", "disputes", ["booking_id"])
    op.create_index("idx_disputes_status", "disputes", ["status", "created_at"])

    # ══════════════════════════════════════════════════════════════════
    # 21. NOTIFICATIONS  (HDQ-021: non-booking dedup at app level)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("booking_id", sa.Integer, sa.ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_read", sa.Boolean, server_default="false"),
        sa.Column("read_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )
    op.execute(
        "CREATE INDEX idx_notifications_user_unread ON notifications(user_id, is_read) "
        "WHERE is_read = FALSE"
    )
    op.execute("CREATE INDEX idx_notifications_user_created ON notifications(user_id, created_at DESC)")
    op.execute(
        "CREATE UNIQUE INDEX idx_notifications_dedup "
        "ON notifications(user_id, event_type, booking_id) "
        "WHERE booking_id IS NOT NULL"
    )

    # ══════════════════════════════════════════════════════════════════
    # 22. ADMIN LOGS  (no FK cascades — RULE-DB-008)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "admin_logs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("admin_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.Integer, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("result", sa.String(20), server_default="success"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.CheckConstraint("result IN ('success','failed')", name="ck_admin_logs_result"),
    )
    op.create_index("idx_admin_logs_entity", "admin_logs", ["entity_type", "entity_id"])
    op.execute("CREATE INDEX idx_admin_logs_admin ON admin_logs(admin_id, created_at DESC)")
    op.execute("CREATE INDEX idx_admin_logs_created ON admin_logs(created_at DESC)")

    # ══════════════════════════════════════════════════════════════════
    # 23. PLATFORM CONFIG (with seed data)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "platform_config",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("key", sa.String(100), nullable=False, unique=True),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )

    # Seed required keys (SPECS §7.1 platform_config comment block)
    op.execute(
        """
        INSERT INTO platform_config (key, value) VALUES
            ('booking_fee', '50'),
            ('booking_fee_gst_rate', '18'),
            ('torqe_gst_number', 'PENDING_REGISTRATION'),
            ('max_vehicles_per_customer', '5'),
            ('kyc_name_match_threshold', '90'),
            ('bayesian_min_reviews', '10'),
            ('ff_pickup_enabled', 'true'),
            ('ff_custom_quotes_enabled', 'true'),
            ('ff_updated_quotes_enabled', 'true'),
            ('ff_online_payment_enabled', 'true'),
            ('ff_kyc_maintenance_mode', 'false')
        """
    )

    # ══════════════════════════════════════════════════════════════════
    # 24. FAILED JOBS  (Celery dead-letter — Impl Plan Area 12)
    # ══════════════════════════════════════════════════════════════════
    op.create_table(
        "failed_jobs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("job_name", sa.String(100), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("error", sa.Text, nullable=False),
        sa.Column("retry_count", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )
    op.execute("CREATE INDEX idx_failed_jobs_created ON failed_jobs(created_at DESC)")


def downgrade() -> None:
    """Drop all tables in reverse dependency order."""
    op.drop_table("failed_jobs")
    op.execute("DELETE FROM platform_config")
    op.drop_table("platform_config")
    op.drop_table("admin_logs")
    op.drop_table("notifications")
    op.drop_table("disputes")
    op.drop_table("reviews")
    op.drop_table("monthly_invoices")
    op.drop_table("invoices")
    op.drop_table("driver_tasks")
    op.drop_table("quote_requests")
    op.drop_table("updated_quotes")
    op.drop_table("reconciliation_alerts")
    op.drop_table("payment_events")
    op.drop_table("cancellation_requests")
    op.drop_table("booking_status_history")
    op.drop_table("bookings")
    op.drop_table("provider_slabs")
    op.drop_table("services")
    op.drop_table("service_categories")
    op.drop_table("vehicles")
    op.drop_table("driver_kyc")
    op.drop_table("customer_kyc")
    # Drop the circular FK before dropping tables
    op.drop_constraint("fk_users_provider_id", "users", type_="foreignkey")
    op.drop_table("service_providers")
    op.drop_table("users")
