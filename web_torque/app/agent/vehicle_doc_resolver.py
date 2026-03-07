"""
Vehicle document resolver — MOD-023B (TASK-V1.1-017)

Looks up vehicle documents following the Type A → Type B → fallback hierarchy.
Agent spec §3.3: Never assumes a document exists.

RULE-V1.1-004: Only queries status='active' documents.
RULE-V1.1-008: Pending scrape data is never used.
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vehicle_document import VehicleDocument
from app.repositories import vehicle_doc_repo

logger = logging.getLogger(__name__)


class DocumentResolution:
    """Result of a vehicle document lookup."""

    def __init__(
        self,
        document: VehicleDocument | None,
        resolution_type: str,
        make: str,
        model: str,
        year: int | None,
    ):
        self.document = document
        self.resolution_type = resolution_type  # "type_a" | "type_b" | "none"
        self.make = make
        self.model = model
        self.year = year

    @property
    def found(self) -> bool:
        return self.document is not None

    @property
    def is_general(self) -> bool:
        """True if using Type B (general) fallback."""
        return self.resolution_type == "type_b"

    @property
    def caveat_message(self) -> str | None:
        """Caveat to include when using fallback data."""
        if self.resolution_type == "type_b":
            return (
                f"This is based on general {self.make} {self.model} specs — "
                f"your {self.year} model may differ slightly."
                if self.year
                else None
            )
        if self.resolution_type == "none":
            return (
                f"I don't have specific data for your {self.make} {self.model} "
                "in my knowledge base yet. I can share general guidance — "
                "would that be helpful?"
            )
        return None

    @property
    def content(self) -> dict | None:
        """The document content, or None."""
        return self.document.content if self.document else None


async def resolve(
    db: AsyncSession,
    make: str,
    model: str,
    year: int | None = None,
) -> DocumentResolution:
    """
    Resolve a vehicle document using the fallback hierarchy:
      1. Type A: make + model + year (specific)
      2. Type B: make + model, year = NULL (general)
      3. None (graceful fallback with caveat)

    Always queries status='active' only.
    """
    doc, resolution_type = await vehicle_doc_repo.resolve_document(db, make, model, year)

    logger.info(
        "Document resolution for %s %s %s: %s (doc_id=%s)",
        make, model, year,
        resolution_type,
        doc.id if doc else None,
    )

    return DocumentResolution(
        document=doc,
        resolution_type=resolution_type,
        make=make,
        model=model,
        year=year,
    )
