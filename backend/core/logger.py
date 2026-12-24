"""Activity logger with SHA-256 hash chaining per project."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.models import ActivityLog, Project


def compute_entry_hash(
    seq: int,
    timestamp_iso: str,
    user_id: int,
    project_id: int,
    goal_id: int | None,
    step_num: int,
    agent_role: str,
    action_type: str,
    target: str,
    details_json: str,
    decision: str,
    reason: str,
    prev_hash: str,
) -> str:
    """Compute canonical SHA-256 hash linking this log record to the previous record."""
    payload = json.dumps(
        {
            "seq": seq,
            "timestamp": timestamp_iso,
            "user_id": user_id,
            "project_id": project_id,
            "goal_id": goal_id,
            "step_num": step_num,
            "agent_role": agent_role,
            "action_type": action_type,
            "target": target,
            "details_json": details_json,
            "decision": decision,
            "reason": reason,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def append_activity_log(
    db: Session,
    user_id: int,
    project_id: int,
    goal_id: int | None,
    step_num: int,
    agent_role: str,
    action_type: str,
    target: str,
    details: dict,
    decision: str,
    reason: str,
) -> ActivityLog:
    """Append an activity record chained to the previous project log entry."""
    # Lock project row on Postgres (no-op on SQLite) to serialize per-project seq numbering.
    db.query(Project).filter(Project.id == project_id).with_for_update().first()

    last_row = (
        db.query(ActivityLog)
        .filter(ActivityLog.project_id == project_id)
        .order_by(ActivityLog.seq.desc())
        .first()
    )
    next_seq = (last_row.seq + 1) if last_row else 1
    prev_hash = last_row.entry_hash if last_row else "GENESIS"

    now = datetime.now(timezone.utc).replace(microsecond=0)
    details_json = json.dumps(details or {}, sort_keys=True, separators=(",", ":"))
    entry_hash = compute_entry_hash(
        seq=next_seq,
        timestamp_iso=now.isoformat(),
        user_id=user_id,
        project_id=project_id,
        goal_id=goal_id,
        step_num=step_num,
        agent_role=agent_role,
        action_type=action_type,
        target=target,
        details_json=details_json,
        decision=decision,
        reason=reason,
        prev_hash=prev_hash,
    )

    row = ActivityLog(
        seq=next_seq,
        user_id=user_id,
        project_id=project_id,
        goal_id=goal_id,
        step_num=step_num,
        timestamp=now,
        agent_role=agent_role,
        action_type=action_type,
        target=target,
        details_json=details_json,
        decision=decision,
        reason=reason,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
