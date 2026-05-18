"""
Central model registry — all models imported here for Alembic metadata discovery.
Import order follows CLAUDE.md §7 agent file list.
"""
from app.models.base import Base  # noqa: F401

# ── Core entities ─────────────────────────────────────────────────────
from app.models.user import User, CustomerKYC  # noqa: F401
from app.models.driver_kyc import DriverKYC  # noqa: F401
from app.models.vehicle import Vehicle  # noqa: F401
from app.models.provider import ServiceProvider, ProviderSlab  # noqa: F401
from app.models.service import ServiceCategory, Service  # noqa: F401

# ── Booking domain ────────────────────────────────────────────────────
from app.models.booking import (  # noqa: F401
    Booking,
    BookingStatusHistory,
    CancellationRequest,
)
from app.models.payment import PaymentEvent, ReconciliationAlert  # noqa: F401
from app.models.quote import QuoteRequest, UpdatedQuote  # noqa: F401
from app.models.driver import DriverTask  # noqa: F401

# ── Financial ─────────────────────────────────────────────────────────
from app.models.invoice import Invoice, MonthlyInvoice  # noqa: F401

# ── Social / communication ────────────────────────────────────────────
from app.models.review import Review  # noqa: F401
from app.models.dispute import Dispute  # noqa: F401
from app.models.notification import Notification  # noqa: F401

# ── Admin / platform ──────────────────────────────────────────────────
from app.models.admin import AdminLog, PlatformConfig, FailedJob  # noqa: F401

# ── v1.1 AI Features ─────────────────────────────────────────────────
from app.models.vehicle_document import VehicleDocument  # noqa: F401
from app.models.scrape import (  # noqa: F401
    ScrapeSource,
    ScrapeFingerprint,
    ScrapeApprovalQueue,
)
from app.models.chat import ChatSession, CustomerMemory  # noqa: F401

# ── v1.2 AI Platform ─────────────────────────────────────────────────
from app.models.ai_platform import CustomerContext  # noqa: F401
from app.models.vehicle_usage import VehicleUsage, OdometerReading  # noqa: F401
from app.models.knowledge import (  # noqa: F401
    KnowledgeSource,
    KnowledgeItem,
    ExpertCurationLog,
)
from app.models.maintenance import (  # noqa: F401
    MaintenanceInsight,
    MaintenanceRule,
    MaintenanceSchedule,
)
from app.models.whatsapp import WhatsAppConversation  # noqa: F401
from app.models.buddy import BuddyConversation  # noqa: F401
