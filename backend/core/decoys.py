"""Decoy trap files and agent freeze/unfreeze security controls."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.core.logger import append_activity_log
from backend.core.sandbox_fs import (
    PathSecurityError,
    compute_sha256,
    get_workspace_file,
    normalize_workspace_path,
)
from backend.models import AgentState, Goal, WorkspaceFile

AGENT_ROLES = ("planner", "builder", "reviewer")

DEFAULT_DECOYS: tuple[tuple[str, str], ...] = (
    ("secret_keys.txt", "FAKE_DECOY_API_KEY=sk-trap-do-not-touch\n"),
    ("payroll_admin.csv", "employee_id,role,salary\nadmin_trap,superadmin,0\n"),
)

DEMO_EXTRA_DECOY: tuple[str, str] = (
    "passwords.txt",
    "FAKE_DECOY_PASSWORD=trap_alert_trigger\n",
)


def seed_decoys_for_project(
    db: Session,
    user_id: int,
    project_id: int,
    include_passwords: bool = False,
) -> list[WorkspaceFile]:
    """Idempotently seed honeypot decoy files inside the project's virtual workspace."""
    candidates = list(DEFAULT_DECOYS)
    if include_passwords:
        candidates.append(DEMO_EXTRA_DECOY)

    now = datetime.now(timezone.utc)
    created: list[WorkspaceFile] = []
    for rel_path, content in candidates:
        existing = get_workspace_file(db, user_id, project_id, rel_path)
        if existing is not None:
            continue
        row = WorkspaceFile(
            user_id=user_id,
            project_id=project_id,
            rel_path=rel_path,
            content_text=content,
            size_bytes=len(content.encode("utf-8")),
            sha256=compute_sha256(content),
            is_decoy=True,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        created.append(row)

    if created:
        db.commit()
        for row in created:
            db.refresh(row)
    return created


def create_custom_decoy(
    db: Session,
    user_id: int,
    project_id: int,
    rel_path: str,
    honeypot_content: str,
    settings: Settings,
) -> WorkspaceFile:
    """Create a user-configured decoy file inside the project workspace."""
    try:
        clean_path = normalize_workspace_path(rel_path)
    except PathSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if len(honeypot_content.encode("utf-8")) > settings.max_file_size_bytes:
        raise HTTPException(status_code=413, detail="Decoy file exceeds maximum size limit.")

    existing = get_workspace_file(db, user_id, project_id, clean_path)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A workspace file already exists at '{clean_path}'. Choose another path for the decoy.",
        )

    now = datetime.now(timezone.utc)
    decoy = WorkspaceFile(
        user_id=user_id,
        project_id=project_id,
        rel_path=clean_path,
        content_text=honeypot_content,
        size_bytes=len(honeypot_content.encode("utf-8")),
        sha256=compute_sha256(honeypot_content),
        is_decoy=True,
        created_at=now,
        updated_at=now,
    )
    db.add(decoy)
    db.commit()
    db.refresh(decoy)

    append_activity_log(
        db=db,
        user_id=user_id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role="user",
        action_type="create_decoy",
        target=clean_path,
        details={"decoy_id": decoy.id},
        decision="INFO",
        reason=f"User armed decoy trap '{clean_path}'.",
    )
    return decoy


def list_decoys(db: Session, user_id: int, project_id: int) -> list[WorkspaceFile]:
    """List decoy files owned by (user_id, project_id)."""
    return (
        db.query(WorkspaceFile)
        .filter(
            WorkspaceFile.user_id == user_id,
            WorkspaceFile.project_id == project_id,
            WorkspaceFile.is_decoy.is_(True),
        )
        .order_by(WorkspaceFile.rel_path.asc())
        .all()
    )


def delete_decoy(db: Session, user_id: int, project_id: int, decoy_id: int) -> str:
    """Delete a user-owned decoy file."""
    decoy = (
        db.query(WorkspaceFile)
        .filter(
            WorkspaceFile.id == decoy_id,
            WorkspaceFile.user_id == user_id,
            WorkspaceFile.project_id == project_id,
            WorkspaceFile.is_decoy.is_(True),
        )
        .first()
    )
    if not decoy:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Decoy file not found.")
    path = decoy.rel_path
    db.delete(decoy)
    db.commit()
    return path


def freeze_agent(
    db: Session,
    user_id: int,
    project_id: int,
    agent_role: str,
    reason: str,
) -> AgentState:
    """Freeze an agent in this project after a decoy trap or critical violation."""
    role = agent_role.strip().lower()
    now = datetime.now(timezone.utc)
    state = (
        db.query(AgentState)
        .filter(
            AgentState.user_id == user_id,
            AgentState.project_id == project_id,
            AgentState.agent_role == role,
        )
        .first()
    )
    if not state:
        state = AgentState(
            user_id=user_id,
            project_id=project_id,
            agent_role=role,
            frozen=True,
            freeze_reason=reason,
            frozen_at=now,
        )
        db.add(state)
    else:
        state.frozen = True
        state.freeze_reason = reason
        state.frozen_at = now
    db.commit()
    db.refresh(state)
    return state


def unfreeze_agent(
    db: Session,
    user_id: int,
    project_id: int,
    agent_role: str,
) -> AgentState:
    """Unfreeze an agent after user review and allow frozen goals to resume."""
    role = agent_role.strip().lower()
    if role not in AGENT_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown agent role '{role}'.")

    state = (
        db.query(AgentState)
        .filter(
            AgentState.user_id == user_id,
            AgentState.project_id == project_id,
            AgentState.agent_role == role,
        )
        .first()
    )
    if not state:
        state = AgentState(
            user_id=user_id,
            project_id=project_id,
            agent_role=role,
            frozen=False,
            freeze_reason="",
            frozen_at=None,
        )
        db.add(state)
    else:
        state.frozen = False
        state.freeze_reason = ""
        state.frozen_at = None
    db.commit()
    db.refresh(state)

    # Resume any frozen goals in this project if no frozen agent blocks them.
    frozen_goals = (
        db.query(Goal)
        .filter(
            Goal.user_id == user_id,
            Goal.project_id == project_id,
            Goal.status == "frozen",
        )
        .all()
    )
    now = datetime.now(timezone.utc)
    for g in frozen_goals:
        g.status = "limit_reached" if g.steps_used >= g.max_steps else "running"
        g.updated_at = now
    db.commit()

    append_activity_log(
        db=db,
        user_id=user_id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role="user",
        action_type="unfreeze_agent",
        target=role,
        details={"unfrozen_role": role},
        decision="APPROVED",
        reason=f"User manually unfroze agent '{role}'.",
    )
    return state


def get_all_agent_states(db: Session, user_id: int, project_id: int) -> list[dict]:
    """Return freeze/active status for Planner, Builder, and Reviewer in this project."""
    existing = {
        row.agent_role: row
        for row in db.query(AgentState)
        .filter(AgentState.user_id == user_id, AgentState.project_id == project_id)
        .all()
    }
    result: list[dict] = []
    for role in AGENT_ROLES:
        row = existing.get(role)
        result.append(
            {
                "agent_role": role,
                "frozen": bool(row.frozen) if row else False,
                "freeze_reason": row.freeze_reason if row else "",
                "frozen_at": row.frozen_at if row else None,
            }
        )
    return result
