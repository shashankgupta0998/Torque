"""AI Platform models — MOD-030 (SPECS §19.8).

CustomerContext: the single unified, distilled, agent-facing context per
customer. `facts` is a JSONB blob (vehicles summary, usage, preferences,
recent-interaction summary, open threads). Distinct from customer_memory,
which holds raw per-session summaries.
"""
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, func, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CustomerContext(Base):
    """One row per customer — the distilled, agent-facing context (ARCH-023)."""

    __tablename__ = "customer_context"

    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    facts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
