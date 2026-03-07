"""
Agent router — MOD-023B (TASK-V1.1-018)

Customer-facing endpoints for the vehicle maintenance chatbot.

Endpoints:
  POST /agent/message          → Send message, get reply
  GET  /agent/sessions         → List customer's sessions
  GET  /agent/session/{id}     → Get session details
  POST /agent/session/{id}/end → End a session

Auth: Bearer (customer, KYC verified) on all routes.
ARCH-001: RBAC via Depends() on every route.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import agent_service
from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import get_current_user, require_kyc_verified
from app.models.chat import ChatSession
from app.models.user import User
from app.schemas.agent import (
    AgentMessageDTO,
    AgentMessageResponse,
    AgentSessionListItem,
    AgentSessionResponse,
    EndSessionResponse,
)

router = APIRouter(tags=["Agent"])


# ══════════════════════════════════════════════════════════════════════
# Send message
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/agent/message",
    response_model=AgentMessageResponse,
)
async def send_message(
    body: AgentMessageDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /agent/message — send a message to the maintenance agent.

    Bearer (customer, KYC verified).
    Creates a new session if session_id not provided.
    Returns agent's reply with optional rich card and quick replies.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can use the agent")

    result = await agent_service.handle_message(
        db,
        customer_id=user.id,
        message=body.message,
        session_id=body.session_id,
        vehicle_id=body.vehicle_id,
    )
    await db.commit()

    return AgentMessageResponse(**result)


# ══════════════════════════════════════════════════════════════════════
# List sessions
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/agent/sessions",
    response_model=list[AgentSessionListItem],
)
async def list_sessions(
    status: str | None = Query(None, pattern="^(active|ended|summarised)$"),
    limit: int = Query(20, ge=1, le=50),
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /agent/sessions — list customer's chat sessions.

    Bearer (customer, KYC verified).
    Returns most recent sessions first.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")

    query = (
        select(ChatSession)
        .where(ChatSession.customer_id == user.id)
        .order_by(desc(ChatSession.last_active_at))
        .limit(limit)
    )
    if status:
        query = query.where(ChatSession.status == status)

    result = await db.execute(query)
    sessions = list(result.scalars().all())

    return [
        AgentSessionListItem(
            session_id=s.id,
            vehicle_context=s.vehicle_context,
            status=s.status,
            started_at=s.started_at.isoformat() if s.started_at else None,
            last_active_at=s.last_active_at.isoformat() if s.last_active_at else None,
            message_count=len(s.messages) if s.messages else 0,
        )
        for s in sessions
    ]


# ══════════════════════════════════════════════════════════════════════
# Get session
# ══════════════════════════════════════════════════════════════════════


@router.get(
    "/agent/session/{session_id}",
    response_model=AgentSessionResponse,
)
async def get_session(
    session_id: str,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /agent/session/{id} — get session details with message history.

    Bearer (customer, KYC verified).
    AC-AGENT-012: Only the owning customer can access their sessions.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")

    session_data = await agent_service.get_session(db, session_id, user.id)
    if session_data is None:
        raise AppException(404, "NOT_FOUND", "Session not found")

    return AgentSessionResponse(**session_data)


# ══════════════════════════════════════════════════════════════════════
# End session
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/agent/session/{session_id}/end",
    response_model=EndSessionResponse,
)
async def end_session(
    session_id: str,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /agent/session/{id}/end — end an active session.

    Bearer (customer, KYC verified).
    Triggers async summarise_session Celery job.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can use the agent")

    success = await agent_service.end_session(db, session_id, user.id)
    if not success:
        raise AppException(404, "NOT_FOUND", "Session not found or already ended")

    await db.commit()

    return EndSessionResponse(
        success=True,
        message="Session ended. A summary will be saved for future reference.",
    )
