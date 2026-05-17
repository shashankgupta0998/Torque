"""Expert router — MOD-029 (SPECS §19.7).

The protected `/expert` namespace for the independent expert role. This issue
stands up the namespace with a stub section endpoint; the curation queue and
maintenance-rule tools arrive with later MOD-029 issues.
"""
from fastapi import APIRouter, Depends

from app.dependencies.auth import require_expert
from app.models.user import User

router = APIRouter(tags=["Expert"])


@router.get("/expert/section")
async def expert_section(user: User = Depends(require_expert)):
    """GET /expert/section — the expert's landing section.

    Stub: confirms the authenticated user is an expert and names the tools
    that later MOD-029 issues will fill in.
    """
    return {
        "role": "expert",
        "section": "expert_curation",
        "tools": ["knowledge_curation_queue", "maintenance_rules"],
        "status": "stub",
    }
