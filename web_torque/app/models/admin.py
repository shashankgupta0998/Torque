"""
AdminLog, PlatformConfig, FailedJob models — SPECS §7.1
RULE-DB-008: admin_logs has no FK cascades — audit rows are permanent.
BR-SEC-005: Log written BEFORE the action (log-before-act).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AdminLog(Base):
    """Append-only audit trail — no FK cascades (RULE-DB-008).
    2-year retention (PRD §20.3).
    """

    __tablename__ = "admin_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),  # No ON DELETE CASCADE — permanent (RULE-DB-008)
        nullable=False,
    )
    action: Mapped[str] = mapped_column(
        String(100), nullable=False
    )  # e.g. "booking_status_override", "provider_suspension"
    entity_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # "booking", "provider", "user", etc.
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # mandatory for all override actions (BR-SEC-005)
    result: Mapped[str] = mapped_column(String(20), default="success")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "result IN ('pending','success','failed')",
            name="ck_admin_logs_result",
        ),
        Index("idx_admin_logs_entity", "entity_type", "entity_id"),
        Index("idx_admin_logs_admin", "admin_id", created_at.desc()),
        Index("idx_admin_logs_created", created_at.desc()),
    )


class PlatformConfig(Base):
    """Key-value platform configuration — PRD §25.1.
    All values stored as TEXT; cast on read at application level.
    See seed keys in migration.
    """

    __tablename__ = "platform_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )


class FailedJob(Base):
    """Celery dead-letter store — Impl Plan Area 12.
    Jobs that exhaust all retries are logged here for admin review.
    """

    __tablename__ = "failed_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_name: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    error: Mapped[str] = mapped_column(Text, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_failed_jobs_created", created_at.desc()),
    )
