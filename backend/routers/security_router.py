"""User-scoped activity log and firewall evaluation routes (Phase 1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.config import Settings, get_settings
from backend.core.firewall import evaluate_action
from backend.core.logger import append_activity_log
from backend.models import ActivityLog, User
from backend.schemas import ActionProposalRequest, ActivityLogOut

router = APIRouter(prefix="/projects/{project_id}", tags=["security"])


@router.get("/logs", response_model=list[ActivityLogOut])
def get_activity_logs(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[ActivityLogOut]:
    get_owned_project(db, project_id, current_user.id)
    rows = (
        db.query(ActivityLog)
        .filter(ActivityLog.project_id == project_id, ActivityLog.user_id == current_user.id)
        .order_by(ActivityLog.seq.desc())
        .limit(200)
        .all()
    )
    return [ActivityLogOut.model_validate(r) for r in rows]


@router.post("/firewall/check")
def check_firewall_rule(
    project_id: int,
    body: ActionProposalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Dry-run an agent action through the Code Firewall and record it in the activity log."""
    get_owned_project(db, project_id, current_user.id)
    verdict = evaluate_action(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        agent_role=body.agent_role,
        action_type=body.action_type,
        target=body.target,
        content=body.content,
        step_num=1,
        settings=settings,
    )
    append_activity_log(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        goal_id=None,
        step_num=0,
        agent_role=body.agent_role.strip().lower(),
        action_type=body.action_type.strip().lower(),
        target=verdict.normalized_target or body.target,
        details={"firewall_probe": True},
        decision=verdict.decision,
        reason=verdict.reason,
    )
    return {
        "decision": verdict.decision,
        "reason": verdict.reason,
        "normalized_target": verdict.normalized_target,
        "is_decoy_hit": verdict.is_decoy_hit,
    }
