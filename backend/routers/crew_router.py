"""User-scoped crew execution routes (Phase 1: Builder goals, steps, messages, and approvals)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.config import Settings, get_settings
from backend.core.orchestrator import (
    check_daily_limits,
    decide_approval,
    get_or_create_daily_usage,
    run_builder_step,
    run_goal_until_pause,
)
from backend.models import ApprovalRequest, ChatMessage, Goal, User
from backend.schemas import (
    ApprovalDecisionRequest,
    ApprovalOut,
    GoalCreateRequest,
    GoalOut,
    MessageOut,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["crew"])


def _get_owned_goal(db: Session, project_id: int, goal_id: int, user_id: int) -> Goal:
    goal = (
        db.query(Goal)
        .filter(Goal.id == goal_id, Goal.project_id == project_id, Goal.user_id == user_id)
        .first()
    )
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")
    return goal


@router.get("/goals", response_model=list[GoalOut])
def list_goals(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[GoalOut]:
    get_owned_project(db, project_id, current_user.id)
    rows = (
        db.query(Goal)
        .filter(Goal.project_id == project_id, Goal.user_id == current_user.id)
        .order_by(Goal.id.desc())
        .all()
    )
    return [GoalOut.model_validate(r) for r in rows]


@router.post("/goals", response_model=GoalOut, status_code=status.HTTP_201_CREATED)
def create_goal(
    project_id: int,
    body: GoalCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> GoalOut:
    get_owned_project(db, project_id, current_user.id)
    usage = get_or_create_daily_usage(db, current_user.id)
    check_daily_limits(usage, body.mode, settings)

    if body.mode == "live" and not settings.gemini_api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Live mode requires GEMINI_API_KEY in server environment variables. Switch to Mock Mode.",
        )

    goal = Goal(
        user_id=current_user.id,
        project_id=project_id,
        prompt=body.prompt,
        mode=body.mode,
        status="running",
        steps_used=0,
        max_steps=settings.max_steps_per_goal,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)

    db.add(
        ChatMessage(
            user_id=current_user.id,
            project_id=project_id,
            goal_id=goal.id,
            step_num=0,
            sender="user",
            content=body.prompt,
            action_summary="GOAL",
        )
    )
    db.commit()

    if body.auto_run:
        goal = run_goal_until_pause(db, goal, settings)
    return GoalOut.model_validate(goal)


@router.post("/goals/{goal_id}/step", response_model=GoalOut)
def step_goal(
    project_id: int,
    goal_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> GoalOut:
    get_owned_project(db, project_id, current_user.id)
    goal = _get_owned_goal(db, project_id, goal_id, current_user.id)
    updated = run_builder_step(db, goal, settings)
    return GoalOut.model_validate(updated)


@router.post("/goals/{goal_id}/run", response_model=GoalOut)
def run_goal(
    project_id: int,
    goal_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> GoalOut:
    get_owned_project(db, project_id, current_user.id)
    goal = _get_owned_goal(db, project_id, goal_id, current_user.id)
    updated = run_goal_until_pause(db, goal, settings)
    return GoalOut.model_validate(updated)


@router.get("/goals/{goal_id}/messages", response_model=list[MessageOut])
def get_goal_messages(
    project_id: int,
    goal_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[MessageOut]:
    get_owned_project(db, project_id, current_user.id)
    _get_owned_goal(db, project_id, goal_id, current_user.id)
    rows = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.project_id == project_id,
            ChatMessage.goal_id == goal_id,
            ChatMessage.user_id == current_user.id,
        )
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return [MessageOut.model_validate(r) for r in rows]


@router.get("/approvals", response_model=list[ApprovalOut])
def list_approvals(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[ApprovalOut]:
    get_owned_project(db, project_id, current_user.id)
    rows = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.project_id == project_id,
            ApprovalRequest.user_id == current_user.id,
        )
        .order_by(ApprovalRequest.id.desc())
        .all()
    )
    return [ApprovalOut.model_validate(r) for r in rows]


@router.post("/approvals/{approval_id}/decide", response_model=ApprovalOut)
def resolve_approval(
    project_id: int,
    approval_id: int,
    body: ApprovalDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> ApprovalOut:
    get_owned_project(db, project_id, current_user.id)
    approval = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.project_id == project_id,
            ApprovalRequest.user_id == current_user.id,
        )
        .first()
    )
    if not approval:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found.",
        )
    resolved = decide_approval(db, approval, body.decision, body.user_note, settings)
    return ApprovalOut.model_validate(resolved)
