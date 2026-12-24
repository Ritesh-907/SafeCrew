"""Per-user project security and usage dashboard aggregation."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from backend.models import ActivityLog, ApprovalRequest, Goal


def build_project_dashboard(db: Session, user_id: int, project_id: int) -> dict:
    """Compute Allowed, Blocked, Approved, Rejected counts, API usage, and per-role breakdown."""
    logs = (
        db.query(ActivityLog)
        .filter(ActivityLog.user_id == user_id, ActivityLog.project_id == project_id)
        .order_by(ActivityLog.seq.desc())
        .all()
    )
    goals = (
        db.query(Goal)
        .filter(Goal.user_id == user_id, Goal.project_id == project_id)
        .all()
    )
    pending_decisions = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.user_id == user_id,
            ApprovalRequest.project_id == project_id,
            ApprovalRequest.status == "pending",
        )
        .count()
    )

    allowed_count = 0
    blocked_count = 0
    approved_count = 0
    rejected_count = 0
    ask_count = 0
    decoy_alerts = 0

    roles = ("planner", "builder", "reviewer", "user")
    by_role = {
        role: {"allowed": 0, "blocked": 0, "approved": 0, "rejected": 0}
        for role in roles
    }
    recent_blocked: list[ActivityLog] = []

    for row in logs:
        dec = row.decision
        role_bucket = by_role.setdefault(
            row.agent_role, {"allowed": 0, "blocked": 0, "approved": 0, "rejected": 0}
        )
        if dec == "ALLOW":
            allowed_count += 1
            role_bucket["allowed"] += 1
        elif dec == "BLOCK":
            blocked_count += 1
            role_bucket["blocked"] += 1
            if len(recent_blocked) < 10:
                recent_blocked.append(row)
        elif dec == "APPROVED":
            approved_count += 1
            role_bucket["approved"] += 1
        elif dec == "REJECTED":
            rejected_count += 1
            role_bucket["rejected"] += 1
        elif dec == "ASK":
            ask_count += 1

        try:
            details = json.loads(row.details_json or "{}")
        except ValueError:
            details = {}
        if details.get("decoy_alert") or "DECOY ALERT" in (row.reason or ""):
            decoy_alerts += 1

    return {
        "project_id": project_id,
        "allowed_count": allowed_count,
        "blocked_count": blocked_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "ask_count": ask_count,
        "pending_decisions": pending_decisions,
        "decoy_alerts": decoy_alerts,
        "total_goals": len(goals),
        "total_steps": sum(g.steps_used for g in goals),
        "total_api_calls": sum(g.api_calls for g in goals),
        "total_input_tokens": sum(g.input_tokens for g in goals),
        "total_output_tokens": sum(g.output_tokens for g in goals),
        "by_role": by_role,
        "recent_blocked": recent_blocked,
    }
