"""
Diff engine — MOD-023A (TASK-V1.1-007)

Computes structured diffs between existing vehicle document content
and newly scraped data.

RULE-V1.1-003: Same SHA-256 hash → skip entirely. Different hash → diff only changes.
Only the diff is queued for admin review — never the full document.
"""
import logging
from typing import Any

logger = logging.getLogger(__name__)


def compute_diff(
    existing: dict[str, Any] | None,
    incoming: dict[str, Any],
) -> dict[str, Any]:
    """
    Compute a structured diff between existing and incoming vehicle data.

    Returns a dict where each key maps to:
      {
        "action": "added" | "modified" | "removed",
        "old": <old value or None>,
        "new": <new value or None>,
      }

    For nested dicts (like service_intervals, fluid_specs), diffs are
    computed at the leaf level.

    If existing is None (new document), all fields are "added".
    """
    if existing is None:
        # Brand new document — everything is new
        return {
            key: {"action": "added", "old": None, "new": value}
            for key, value in incoming.items()
        }

    diff: dict[str, Any] = {}

    # Keys in incoming that are new or modified
    for key, new_val in incoming.items():
        old_val = existing.get(key)

        if old_val is None:
            diff[key] = {"action": "added", "old": None, "new": new_val}
        elif isinstance(new_val, dict) and isinstance(old_val, dict):
            # Nested dict — diff at leaf level
            nested = _diff_dicts(old_val, new_val)
            if nested:
                diff[key] = {
                    "action": "modified",
                    "old": old_val,
                    "new": new_val,
                    "nested_changes": nested,
                }
        elif isinstance(new_val, list) and isinstance(old_val, list):
            # List comparison — compare by string repr for simplicity
            if _lists_differ(old_val, new_val):
                diff[key] = {"action": "modified", "old": old_val, "new": new_val}
        elif new_val != old_val:
            diff[key] = {"action": "modified", "old": old_val, "new": new_val}

    # Keys in existing that are removed in incoming
    for key in existing:
        if key not in incoming:
            diff[key] = {"action": "removed", "old": existing[key], "new": None}

    return diff


def _diff_dicts(old: dict, new: dict) -> dict[str, Any]:
    """Compute leaf-level diff between two dicts."""
    changes: dict[str, Any] = {}

    for k, v in new.items():
        if k not in old:
            changes[k] = {"action": "added", "old": None, "new": v}
        elif old[k] != v:
            changes[k] = {"action": "modified", "old": old[k], "new": v}

    for k in old:
        if k not in new:
            changes[k] = {"action": "removed", "old": old[k], "new": None}

    return changes


def _lists_differ(old: list, new: list) -> bool:
    """Check if two lists differ (order-sensitive comparison)."""
    if len(old) != len(new):
        return True
    return any(a != b for a, b in zip(old, new))


def has_changes(diff: dict[str, Any]) -> bool:
    """Check if a diff contains any actual changes."""
    return len(diff) > 0


def diff_summary(diff: dict[str, Any]) -> str:
    """
    Generate a human-readable summary of changes.
    Used for admin notification messages.
    """
    if not diff:
        return "No changes detected."

    added = sum(1 for v in diff.values() if v.get("action") == "added")
    modified = sum(1 for v in diff.values() if v.get("action") == "modified")
    removed = sum(1 for v in diff.values() if v.get("action") == "removed")

    parts = []
    if added:
        parts.append(f"{added} field(s) added")
    if modified:
        parts.append(f"{modified} field(s) modified")
    if removed:
        parts.append(f"{removed} field(s) removed")

    return ", ".join(parts) + "."
