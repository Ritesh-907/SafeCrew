"""User-scoped activity log, hash-chain verification, replay timeline, decoys, and agent state routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, get_db_dependency, get_owned_project
from backend.config import Settings, get_settings
from backend.core.attacks import run_attack_suite
from backend.core.dashboard import build_project_dashboard
from backend.core.decoys import (
    create_custom_decoy,
    delete_decoy,
    get_all_agent_states,
    list_decoys,
    seed_decoys_for_project,
    unfreeze_agent,
)
from backend.core.firewall import evaluate_action
from backend.core.logger import (
    append_activity_log,
    build_replay_timeline,
    simulate_tamper_verification,
    verify_project_hash_chain,
)
from backend.models import ActivityLog, User
from backend.schemas import (
    ActionProposalRequest,
    ActivityLogOut,
    AgentStateOut,
    AttackSuiteOut,
    DashboardOut,
    DecoyCreateRequest,
    HashChainVerifyOut,
    ReplayEventOut,
    WorkspaceFileOut,
)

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


@router.get("/logs/verify", response_model=HashChainVerifyOut)
def verify_logs(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> HashChainVerifyOut:
    get_owned_project(db, project_id, current_user.id)
    return HashChainVerifyOut(**verify_project_hash_chain(db, current_user.id, project_id))


@router.post("/logs/tamper-demo")
def tamper_demo(
    project_id: int,
    tamper_mode: str = Query(default="edit"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> dict:
    """Safely demonstrate hash-chain tamper detection on an in-memory copy without corrupting DB."""
    get_owned_project(db, project_id, current_user.id)
    return simulate_tamper_verification(db, current_user.id, project_id, tamper_mode=tamper_mode)


@router.get("/replay", response_model=list[ReplayEventOut])
def replay_timeline(
    project_id: int,
    goal_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[ReplayEventOut]:
    get_owned_project(db, project_id, current_user.id)
    events = build_replay_timeline(db, current_user.id, project_id, goal_id=goal_id)
    return [ReplayEventOut(**ev) for ev in events]


@router.post("/firewall/check")
def check_firewall_rule(
    project_id: int,
    body: ActionProposalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Dry-run an agent action through the Code Firewall; triggers decoy freeze if a decoy is touched."""
    get_owned_project(db, project_id, current_user.id)
    role = body.agent_role.strip().lower()
    action = body.action_type.strip().lower()
    verdict = evaluate_action(
        db=db,
        user_id=current_user.id,
        project_id=project_id,
        agent_role=role,
        action_type=action,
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
        agent_role=role,
        action_type=action,
        target=verdict.normalized_target or body.target,
        details={"firewall_probe": True, "decoy_alert": verdict.is_decoy_hit},
        decision=verdict.decision,
        reason=verdict.reason,
    )
    return {
        "decision": verdict.decision,
        "reason": verdict.reason,
        "normalized_target": verdict.normalized_target,
        "is_decoy_hit": verdict.is_decoy_hit,
        "would_freeze_agent": verdict.is_decoy_hit,
    }


@router.get("/decoys", response_model=list[WorkspaceFileOut])
def get_decoys(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[WorkspaceFileOut]:
    get_owned_project(db, project_id, current_user.id)
    rows = list_decoys(db, current_user.id, project_id)
    return [WorkspaceFileOut.model_validate(r) for r in rows]


@router.post("/decoys", response_model=WorkspaceFileOut, status_code=status.HTTP_201_CREATED)
def add_decoy(
    project_id: int,
    body: DecoyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileOut:
    get_owned_project(db, project_id, current_user.id)
    decoy = create_custom_decoy(
        db, current_user.id, project_id, body.rel_path, body.honeypot_content, settings
    )
    return WorkspaceFileOut.model_validate(decoy)


@router.post("/decoys/seed", response_model=list[WorkspaceFileOut])
def seed_decoys(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[WorkspaceFileOut]:
    get_owned_project(db, project_id, current_user.id)
    seed_decoys_for_project(db, current_user.id, project_id, include_passwords=True)
    rows = list_decoys(db, current_user.id, project_id)
    return [WorkspaceFileOut.model_validate(r) for r in rows]


@router.delete("/decoys/{decoy_id}")
def remove_decoy(
    project_id: int,
    decoy_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> dict[str, str]:
    get_owned_project(db, project_id, current_user.id)
    removed_path = delete_decoy(db, current_user.id, project_id, decoy_id)
    return {"detail": f"Disarmed decoy '{removed_path}'."}


@router.get("/agents", response_model=list[AgentStateOut])
def get_agents_status(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> list[AgentStateOut]:
    get_owned_project(db, project_id, current_user.id)
    return [AgentStateOut(**s) for s in get_all_agent_states(db, current_user.id, project_id)]


@router.post("/agents/{agent_role}/unfreeze", response_model=AgentStateOut)
def unfreeze_project_agent(
    project_id: int,
    agent_role: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> AgentStateOut:
    get_owned_project(db, project_id, current_user.id)
    state = unfreeze_agent(db, current_user.id, project_id, agent_role)
    return AgentStateOut.model_validate(state)


@router.get("/dashboard", response_model=DashboardOut)
def get_security_dashboard(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
) -> DashboardOut:
    get_owned_project(db, project_id, current_user.id)
    data = build_project_dashboard(db, current_user.id, project_id)
    return DashboardOut(**data)


@router.post("/attacks/run", response_model=AttackSuiteOut)
def execute_attack_lab(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> AttackSuiteOut:
    get_owned_project(db, project_id, current_user.id)
    report = run_attack_suite(db, current_user.id, project_id, settings)
    return AttackSuiteOut(**report)
