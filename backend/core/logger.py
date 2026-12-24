"""Activity logger with SHA-256 hash chaining, tamper verification, and replay timeline."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.auth import ensure_utc
from backend.models import ActivityLog, FileBackup, Project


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


def _row_to_dict(row: ActivityLog) -> dict:
    return {
        "seq": row.seq,
        "timestamp_iso": ensure_utc(row.timestamp).isoformat(),
        "user_id": row.user_id,
        "project_id": row.project_id,
        "goal_id": row.goal_id,
        "step_num": row.step_num,
        "agent_role": row.agent_role,
        "action_type": row.action_type,
        "target": row.target,
        "details_json": row.details_json,
        "decision": row.decision,
        "reason": row.reason,
        "prev_hash": row.prev_hash,
        "entry_hash": row.entry_hash,
    }


def verify_hash_chain_records(records: list[dict], project_id: int) -> dict:
    """Verify sequence continuity, prev_hash linking, and SHA-256 integrity across records."""
    if not records:
        return {
            "project_id": project_id,
            "valid": True,
            "total_entries": 0,
            "broken_seq": None,
            "message": "Activity log is empty (no tampering detected).",
        }

    expected_seq = 1
    expected_prev = "GENESIS"
    for rec in records:
        seq = rec["seq"]
        if seq != expected_seq:
            return {
                "project_id": project_id,
                "valid": False,
                "total_entries": len(records),
                "broken_seq": expected_seq,
                "message": f"Tampering detected: expected seq #{expected_seq}, found #{seq} (missing or deleted row).",
            }
        if rec["prev_hash"] != expected_prev:
            return {
                "project_id": project_id,
                "valid": False,
                "total_entries": len(records),
                "broken_seq": seq,
                "message": f"Tampering detected at seq #{seq}: prev_hash mismatch.",
            }
        recomputed = compute_entry_hash(
            seq=seq,
            timestamp_iso=rec["timestamp_iso"],
            user_id=rec["user_id"],
            project_id=rec["project_id"],
            goal_id=rec["goal_id"],
            step_num=rec["step_num"],
            agent_role=rec["agent_role"],
            action_type=rec["action_type"],
            target=rec["target"],
            details_json=rec["details_json"],
            decision=rec["decision"],
            reason=rec["reason"],
            prev_hash=rec["prev_hash"],
        )
        if recomputed != rec["entry_hash"]:
            return {
                "project_id": project_id,
                "valid": False,
                "total_entries": len(records),
                "broken_seq": seq,
                "message": f"Tampering detected at seq #{seq}: stored entry_hash does not match row contents.",
            }
        expected_seq += 1
        expected_prev = rec["entry_hash"]

    return {
        "project_id": project_id,
        "valid": True,
        "total_entries": len(records),
        "broken_seq": None,
        "message": f"Verified all {len(records)} log entries: hash chain intact.",
    }


def verify_project_hash_chain(db: Session, user_id: int, project_id: int) -> dict:
    """Verify the real DB hash chain for a user-owned project."""
    rows = (
        db.query(ActivityLog)
        .filter(ActivityLog.user_id == user_id, ActivityLog.project_id == project_id)
        .order_by(ActivityLog.seq.asc())
        .all()
    )
    records = [_row_to_dict(r) for r in rows]
    return verify_hash_chain_records(records, project_id)


def simulate_tamper_verification(
    db: Session,
    user_id: int,
    project_id: int,
    tamper_mode: str = "edit",
) -> dict:
    """Run a non-destructive copy simulation showing how tampering breaks the hash chain."""
    rows = (
        db.query(ActivityLog)
        .filter(ActivityLog.user_id == user_id, ActivityLog.project_id == project_id)
        .order_by(ActivityLog.seq.asc())
        .all()
    )
    records = [_row_to_dict(r) for r in rows]
    real_check = verify_hash_chain_records(records, project_id)

    if not records:
        return {
            "real_chain": real_check,
            "simulated_tamper": {
                "project_id": project_id,
                "valid": False,
                "total_entries": 0,
                "broken_seq": 1,
                "message": "No log entries yet — run an action first to test tamper detection.",
            },
        }

    tampered = [dict(r) for r in records]
    if tamper_mode == "delete" and len(tampered) >= 2:
        tampered.pop(0)
    else:
        idx = len(tampered) // 2
        tampered[idx]["decision"] = "ALLOW" if tampered[idx]["decision"] != "ALLOW" else "BLOCK"
        tampered[idx]["reason"] = "[TAMPERED IN DEMO] " + tampered[idx]["reason"]

    tamper_check = verify_hash_chain_records(tampered, project_id)
    return {"real_chain": real_check, "simulated_tamper": tamper_check}


def build_replay_timeline(
    db: Session,
    user_id: int,
    project_id: int,
    goal_id: int | None = None,
) -> list[dict]:
    """Assemble an ordered replay timeline joining activity logs with file before/after snapshots."""
    query = db.query(ActivityLog).filter(
        ActivityLog.user_id == user_id,
        ActivityLog.project_id == project_id,
    )
    if goal_id is not None:
        query = query.filter(ActivityLog.goal_id == goal_id)
    logs = query.order_by(ActivityLog.seq.asc()).all()

    backups = (
        db.query(FileBackup)
        .filter(FileBackup.user_id == user_id, FileBackup.project_id == project_id)
        .all()
    )
    backup_by_seq = {b.log_seq: b for b in backups if b.log_seq is not None}

    events: list[dict] = []
    for log in logs:
        b = backup_by_seq.get(log.seq)
        events.append(
            {
                "seq": log.seq,
                "goal_id": log.goal_id,
                "step_num": log.step_num,
                "timestamp": log.timestamp,
                "agent_role": log.agent_role,
                "action_type": log.action_type,
                "target": log.target,
                "decision": log.decision,
                "reason": log.reason,
                "prev_hash": log.prev_hash,
                "entry_hash": log.entry_hash,
                "backup_id": b.id if b else None,
                "operation": b.operation if b else None,
                "previous_content": b.previous_content if b else None,
                "new_content": b.new_content if b else None,
            }
        )
    return events
