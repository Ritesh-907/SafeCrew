"""User-scoped crew execution routes (Team & Builder goals, Tasks, Challenges, Approvals, Stand-up)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.config import Settings, get_settings
from backend.core.orchestrator import (
    check_daily_limits,
    decide_approval,
    decide_challenge,
    generate_standup_report,
    get_or_create_daily_usage,
    run_goal_step,
    run_goal_until_pause,
)
from backend.core.sandbox_fs import PathSecurityError, normalize_workspace_path
from backend.models import ApprovalRequest, ChatMessage, Goal, GoalConfig, Task, User
from backend.schemas import (
    ApprovalDecisionRequest,
    ApprovalOut,
    ChallengeDecisionRequest,
    GoalCreateRequest,
    GoalOut,
    MessageOut,
    StandupReportOut,
    TaskCreateRequest,
    TaskOut,
    TaskStatusUpdateRequest,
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
        GoalConfig(
            goal_id=goal.id,
            user_id=current_user.id,
            project_id=project_id,
            workflow=body.workflow,
            simulate_challenge=body.simulate_challenge,
        )
    )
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
    updated = run_goal_step(db, goal, settings)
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


@router.post("/challenges/{approval_id}/decide", response_model=ApprovalOut)
def resolve_challenge(
    project_id: int,
    approval_id: int,
    body: ChallengeDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> ApprovalOut:
    get_owned_project(db, project_id, current_user.id)
    challenge = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.project_id == project_id,
            ApprovalRequest.user_id == current_user.id,
        )
        .first()
    )
    if not challenge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Challenge request not found.",
        )
    resolved = decide_challenge(db, challenge, body.decision, body.user_note)
    return ApprovalOut.model_validate(resolved)


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    project_id: int,
    goal_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[TaskOut]:
    get_owned_project(db, project_id, current_user.id)
    query = db.query(Task).filter(Task.project_id == project_id, Task.user_id == current_user.id)
    if goal_id is not None:
        query = query.filter(Task.goal_id == goal_id)
    rows = query.order_by(Task.id.asc()).all()
    return [TaskOut.model_validate(r) for r in rows]


@router.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_manual_task(
    project_id: int,
    body: TaskCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> TaskOut:
    get_owned_project(db, project_id, current_user.id)
    clean_target = ""
    if body.target_file.strip():
        try:
            clean_target = normalize_workspace_path(body.target_file)
        except PathSecurityError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    task = Task(
        user_id=current_user.id,
        project_id=project_id,
        goal_id=None,
        title=body.title,
        description=body.description,
        target_file=clean_target,
        status="todo",
        assignee="builder",
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return TaskOut.model_validate(task)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task_status(
    project_id: int,
    task_id: int,
    body: TaskStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> TaskOut:
    get_owned_project(db, project_id, current_user.id)
    task = (
        db.query(Task)
        .filter(Task.id == task_id, Task.project_id == project_id, Task.user_id == current_user.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    task.status = body.status
    if body.reviewer_note.strip():
        task.reviewer_note = body.reviewer_note.strip()
    task.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(task)
    return TaskOut.model_validate(task)


@router.get("/standup", response_model=StandupReportOut)
def get_standup_report(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> StandupReportOut:
    get_owned_project(db, project_id, current_user.id)
    report = generate_standup_report(db, current_user.id, project_id)
    return StandupReportOut(**report)
