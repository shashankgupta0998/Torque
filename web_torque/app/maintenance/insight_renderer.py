"""Maintenance-insight text rendering — MOD-026 (ARCH-021, ARCH-025).

The rules engine decides every task's status; this module only renders that
decided status into customer-facing recommendation/reason prose. A cheap-tier
model does the rendering in production; a deterministic template is the
fallback when no model is configured and on any model error — AI features
never hard-fail.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from app.ai_platform import model_router
from app.config import settings
from app.maintenance.rules_engine import TaskStatus

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InsightText:
    """Rendered recommendation/reason prose for one maintenance task."""

    recommendation: str
    reason: str


# Per-status fallback templates: (recommendation, reason). `not_needed` has no
# template reason — it always carries the expert rule's stated reason.
_TEMPLATES: dict[str, tuple[str, str | None]] = {
    "due": (
        "Book {task} for your {vehicle} now — it has reached its service interval.",
        "{task} is due based on your vehicle's usage and the manufacturer schedule.",
    ),
    "due_soon": (
        "Plan {task} for your {vehicle} soon.",
        "{task} is approaching its manufacturer service interval.",
    ),
    "not_due": (
        "No action needed yet for {task}.",
        "{task} is comfortably within its service interval.",
    ),
    "not_needed": (
        "{task} is not needed for your {vehicle}.",
        "An automotive expert has marked this task unnecessary for this vehicle.",
    ),
}


def template_render(task: TaskStatus, vehicle_label: str) -> InsightText:
    """Deterministic recommendation/reason text for a decided task."""
    rec_t, reason_t = _TEMPLATES.get(
        task.status,
        ("Review {task} for your {vehicle}.", "Status: {task}."),
    )
    fmt = {"task": task.task_label, "vehicle": vehicle_label or "vehicle"}
    recommendation = rec_t.format(**fmt)
    # An expert override always supplies its own reason — prefer it.
    reason = task.reason or (reason_t or "").format(**fmt)
    return InsightText(recommendation=recommendation, reason=reason)


async def render_insights(
    tasks: list[TaskStatus], vehicle_label: str
) -> list[InsightText]:
    """Render every task's recommendation/reason text.

    Uses the cheap-tier model when one is configured; falls back to
    deterministic templates otherwise and on any model failure.
    """
    if not tasks:
        return []
    if not settings.ANTHROPIC_API_KEY:
        return [template_render(t, vehicle_label) for t in tasks]
    try:
        return await _model_render(tasks, vehicle_label)
    except Exception as exc:  # never hard-fail — fall back to templates
        logger.warning("Insight model render failed (%s); using templates", exc)
        return [template_render(t, vehicle_label) for t in tasks]


async def _model_render(
    tasks: list[TaskStatus], vehicle_label: str
) -> list[InsightText]:
    """Render all of a vehicle's tasks in one cheap-tier model call.

    The model receives the *already-decided* status for each task and only
    writes prose — it never changes a status (ARCH-021).
    """
    import anthropic

    model = model_router.resolve("cheap")
    decided = [
        {
            "task_code": t.task_code,
            "task_label": t.task_label,
            "status": t.status,
            "expert_reason": t.reason,
        }
        for t in tasks
    ]
    prompt = (
        "You write short maintenance notes for a car owner. For each task "
        "below the maintenance status is ALREADY DECIDED — do not change it. "
        "Return a JSON array, one object per task in the same order, each "
        '{"recommendation": str, "reason": str}: a one-sentence recommendation '
        "and a one-sentence plain-language reason. If expert_reason is given, "
        f"base the reason on it.\n\nVehicle: {vehicle_label}\n"
        f"Tasks: {json.dumps(decided)}"
    )
    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    response = await client.messages.create(
        model=model,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    parsed = json.loads(response.content[0].text)
    if not isinstance(parsed, list) or len(parsed) != len(tasks):
        raise ValueError("model returned a mismatched insight list")
    return [
        InsightText(
            recommendation=str(item["recommendation"]),
            reason=str(item["reason"]),
        )
        for item in parsed
    ]
