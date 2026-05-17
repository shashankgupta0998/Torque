"""Vehicle usage models — MOD-024 (SPECS §19.2).

VehicleUsage: one row per vehicle — the driving profile. The minimal profile
(terrain_profile + monthly_km_band) is set at registration; trip_pattern and
use_type are enriched later by the buddy agent (MOD-028).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

_TERRAIN = ("city", "highway", "mixed", "rough")
_KM_BAND = ("lt_500", "500_1500", "1500_3000", "gt_3000")
_SOURCE = ("registration", "buddy_agent")


class VehicleUsage(Base):
    """One row per vehicle — the driving profile (SPECS §19.2, BR-USAGE-001)."""

    __tablename__ = "vehicle_usage"

    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    terrain_profile: Mapped[str] = mapped_column(String(20), nullable=False)
    monthly_km_band: Mapped[str] = mapped_column(String(20), nullable=False)
    trip_pattern: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    use_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    profile_source: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="registration"
    )
    profile_updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            f"terrain_profile IN {_TERRAIN}", name="ck_vehicle_usage_terrain"
        ),
        CheckConstraint(
            f"monthly_km_band IN {_KM_BAND}", name="ck_vehicle_usage_km_band"
        ),
        CheckConstraint(
            f"profile_source IN {_SOURCE}", name="ck_vehicle_usage_source"
        ),
    )
