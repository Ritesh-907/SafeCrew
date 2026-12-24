"""Phase 1 orchestrator: Builder step execution, daily limits, firewall enforcement, and approvals."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.core.agents import propose_builder_action
from backend.core.firewall import evaluate_action
from backend.core.logger import append_activity_log
from backend.core.sandbox_fs import (
    FileLimitError,
    PathSecurityError,
    delete_workspace_file,
    list_workspace_files,
    read_workspace_file,
    write_workspace_file,
)
from backend.models import ApprovalRequest, ChatMessage, DailyUsage, Goal


def _today_utc_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def get_or_create_daily_usage(db: Session, user_id: int) -> DailyUsage:
    """Return today's DailyUsage record for the user."""
    today = _today_utc_str()
    usage = (
        db.query(DailyUsage)
        .filter(DailyUsage.user_id == user_id, DailyUsage.usage_date == today)
        .first()
    )
    if usage:
        return usage

    usage = DailyUsage(
        user_id=user_id,
        usage_date=today,
        agent_steps=0,
        live_api_calls=0,
        total_tokens=0,
    )
    db.add(usage)
    db.commit()
    db.refresh(usage)
    return usage


def check_daily_limits(usage: DailyUsage, mode: str, settings: Settings) -> None:
    """Enforce per-user daily step and live API call quotas."""
    if usage.agent_steps >= settings.daily_step_limit_per_user:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Daily step limit ({settings.daily_step_limit_per_user}) reached for today. "
                "Please try again tomorrow (UTC)."
            ),
        )
    if mode == "live" and usage.live_api_calls >= settings.daily_live_llm_limit_per_user:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Daily live LLM API call limit ({settings.daily_live_llm_limit_per_user}) reached. "
                "Switch to Mock Mode or try again tomorrow (UTC)."
            ),
        )


def _add_message(
    db: Session,
    user_id: int,
    project_id: int,
    goal_id: int,
    step_num: int,
    sender: str,
    content: str,
    action_summary: str = "",
) -> ChatMessage:
    msg = ChatMessage(
        user_id=user_id,
        project_id=project_id,
        goal_id=goal_id,
        step_num=step_num,
        sender=sender,
        content=content,
        action_summary=action_summary[:255],
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def _execute_safe_action(
    db: Session,
    user_id: int,
    project_id: int,
    action_type: str,
    target: str,
    content: str,
    settings: Settings,
) -> str:
    """Run a validated workspace action after Firewall ALLOW or human APPROVAL."""
    if action_type == "list_files":
        files = list_workspace_files(db, user_id, project_id, target)
        names = [f.rel_path for f in files]
        return f"Listed {len(names)} file(s): {', '.join(names) if names else '(empty workspace)'}"
    if action_type == "read_file":
        record = read_workspace_file(db, user_id, project_id, target)
        preview = record.content_text[:200]
        return f"Read '{record.rel_path}' ({record.size_bytes} bytes). Preview: {preview}"
    if action_type == "write_file":
        record, existed = write_workspace_file(db, user_id, project_id, target, content, settings)
        verb = "Overwrote" if existed else "Created"
        return f"{verb} '{record.rel_path}' ({record.size_bytes} bytes)."
    if action_type == "delete_file":
        record = delete_workspace_file(db, user_id, project_id, target)
        return f"Deleted '{record.rel_path}'."
    if action_type == "finish":
        return "Goal marked complete by Builder."
    return f"Action '{action_type}' acknowledged."


def run_builder_step(db: Session, goal: Goal, settings: Settings) -> Goal:
    """Advance a Phase 1 Builder goal by one supervised step."""
    if goal.status == "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Goal is paused waiting for your approval/rejection decision.",
        )
    if goal.status in {"completed", "limit_reached", "failed"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Goal is already '{goal.status}'. Start a new goal to run more steps.",
        )
    if goal.steps_used >= goal.max_steps:
        goal.status = "limit_reached"
        goal.updated_at = datetime.now(timezone.utc)
        db.commit()
        return goal

    usage = get_or_create_daily_usage(db, goal.user_id)
    check_daily_limits(usage, goal.mode, settings)

    next_step = goal.steps_used + 1
    existing_files = [f.rel_path for f in list_workspace_files(db, goal.user_id, goal.project_id)]
    prior_msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.goal_id == goal.id, ChatMessage.user_id == goal.user_id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    history = [f"[{m.sender}] {m.action_summary or m.content}" for m in prior_msgs]

    try:
        llm_res = propose_builder_action(
            goal_prompt=goal.prompt,
            step_num=next_step,
            existing_files=existing_files,
            recent_history=history,
            mode=goal.mode,
            settings=settings,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    goal.steps_used = next_step
    goal.api_calls += llm_res.api_calls
    goal.input_tokens += llm_res.input_tokens
    goal.output_tokens += llm_res.output_tokens
    goal.updated_at = datetime.now(timezone.utc)

    usage.agent_steps += 1
    usage.live_api_calls += llm_res.api_calls
    usage.total_tokens += llm_res.input_tokens + llm_res.output_tokens
    db.commit()

    proposal = llm_res.data
    action_type = str(proposal.get("action_type", "finish")).strip().lower()
    target = str(proposal.get("target", "") or "")
    content = str(proposal.get("content", "") or "")
    builder_msg = str(proposal.get("message", "") or "Proposed next step.")

    verdict = evaluate_action(
        db=db,
        user_id=goal.user_id,
        project_id=goal.project_id,
        agent_role="builder",
        action_type=action_type,
        target=target,
        content=content,
        step_num=next_step,
        settings=settings,
    )

    log_details = {
        "thought": str(proposal.get("thought", "")),
        "content_bytes": len(content.encode("utf-8")) if content else 0,
    }

    if verdict.decision == "BLOCK":
        append_activity_log(
            db=db,
            user_id=goal.user_id,
            project_id=goal.project_id,
            goal_id=goal.id,
            step_num=next_step,
            agent_role="builder",
            action_type=action_type,
            target=verdict.normalized_target or target,
            details=log_details,
            decision="BLOCK",
            reason=verdict.reason,
        )
        _add_message(
            db,
            goal.user_id,
            goal.project_id,
            goal.id,
            next_step,
            "builder",
            builder_msg,
            action_summary=f"BLOCKED {action_type} ({verdict.normalized_target or target})",
        )
        _add_message(
            db,
            goal.user_id,
            goal.project_id,
            goal.id,
            next_step,
            "firewall",
            f"Blocked `{action_type}` on `{verdict.normalized_target or target}`: {verdict.reason}",
            action_summary="BLOCK",
        )
        if goal.steps_used >= goal.max_steps:
            goal.status = "limit_reached"
        db.commit()
        db.refresh(goal)
        return goal

    if verdict.decision == "ASK":
        append_activity_log(
            db=db,
            user_id=goal.user_id,
            project_id=goal.project_id,
            goal_id=goal.id,
            step_num=next_step,
            agent_role="builder",
            action_type=action_type,
            target=verdict.normalized_target,
            details=log_details,
            decision="ASK",
            reason=verdict.reason,
        )
        approval = ApprovalRequest(
            user_id=goal.user_id,
            project_id=goal.project_id,
            goal_id=goal.id,
            step_num=next_step,
            agent_role="builder",
            kind="action_ask",
            action_type=action_type,
            target=verdict.normalized_target,
            payload_json=json.dumps({"content": content}),
            reason=verdict.reason,
            status="pending",
        )
        db.add(approval)
        goal.status = "awaiting_approval"
        db.commit()
        _add_message(
            db,
            goal.user_id,
            goal.project_id,
            goal.id,
            next_step,
            "builder",
            builder_msg,
            action_summary=f"ASK {action_type} {verdict.normalized_target}",
        )
        _add_message(
            db,
            goal.user_id,
            goal.project_id,
            goal.id,
            next_step,
            "firewall",
            f"Approval needed for `{action_type}` on `{verdict.normalized_target}`: {verdict.reason}",
            action_summary="ASK",
        )
        db.refresh(goal)
        return goal

    # verdict.decision == "ALLOW"
    try:
        outcome = _execute_safe_action(
            db=db,
            user_id=goal.user_id,
            project_id=goal.project_id,
            action_type=action_type,
            target=verdict.normalized_target,
            content=content,
            settings=settings,
        )
        decision_recorded = "ALLOW"
        reason_recorded = verdict.reason
    except (FileNotFoundError, FileLimitError, PathSecurityError) as exc:
        outcome = f"Action could not complete: {exc}"
        decision_recorded = "BLOCK"
        reason_recorded = str(exc)

    append_activity_log(
        db=db,
        user_id=goal.user_id,
        project_id=goal.project_id,
        goal_id=goal.id,
        step_num=next_step,
        agent_role="builder",
        action_type=action_type,
        target=verdict.normalized_target,
        details=log_details,
        decision=decision_recorded,
        reason=reason_recorded,
    )
    _add_message(
        db,
        goal.user_id,
        goal.project_id,
        goal.id,
        next_step,
        "builder",
        f"{builder_msg} ({outcome})",
        action_summary=f"{decision_recorded} {action_type} {verdict.normalized_target}".strip(),
    )

    if action_type == "finish":
        goal.status = "completed"
    elif goal.steps_used >= goal.max_steps:
        goal.status = "limit_reached"
    goal.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(goal)
    return goal


def run_goal_until_pause(db: Session, goal: Goal, settings: Settings) -> Goal:
    """Run consecutive steps until completion, approval pause, or step limit."""
    while goal.status == "running" and goal.steps_used < goal.max_steps:
        goal = run_builder_step(db, goal, settings)
    return goal


def decide_approval(
    db: Session,
    approval: ApprovalRequest,
    decision: str,
    user_note: str,
    settings: Settings,
) -> ApprovalRequest:
    """Resolve a pending ASK request as approved or rejected."""
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request #{approval.id} is already '{approval.status}'.",
        )

    now = datetime.now(timezone.utc)
    payload = json.loads(approval.payload_json or "{}")
    content = str(payload.get("content", "") or "")
    goal = db.query(Goal).filter(Goal.id == approval.goal_id, Goal.user_id == approval.user_id).first()

    if decision == "approve":
        try:
            outcome = _execute_safe_action(
                db=db,
                user_id=approval.user_id,
                project_id=approval.project_id,
                action_type=approval.action_type,
                target=approval.target,
                content=content,
                settings=settings,
            )
        except (FileNotFoundError, FileLimitError, PathSecurityError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        approval.status = "approved"
        approval.user_note = user_note.strip()
        approval.resolved_at = now
        append_activity_log(
            db=db,
            user_id=approval.user_id,
            project_id=approval.project_id,
            goal_id=approval.goal_id,
            step_num=approval.step_num,
            agent_role="user",
            action_type=approval.action_type,
            target=approval.target,
            details={"approval_id": approval.id, "user_note": approval.user_note},
            decision="APPROVED",
            reason=f"User approved action: {outcome}",
        )
        if goal:
            _add_message(
                db,
                approval.user_id,
                approval.project_id,
                approval.goal_id,
                approval.step_num,
                "user",
                f"Approved `{approval.action_type}` on `{approval.target}`. ({outcome})",
                action_summary="APPROVED",
            )
            if goal.status == "awaiting_approval":
                goal.status = "limit_reached" if goal.steps_used >= goal.max_steps else "running"
                goal.updated_at = now
    else:
        approval.status = "rejected"
        approval.user_note = user_note.strip()
        approval.resolved_at = now
        append_activity_log(
            db=db,
            user_id=approval.user_id,
            project_id=approval.project_id,
            goal_id=approval.goal_id,
            step_num=approval.step_num,
            agent_role="user",
            action_type=approval.action_type,
            target=approval.target,
            details={"approval_id": approval.id, "user_note": approval.user_note},
            decision="REJECTED",
            reason=f"User rejected action. {approval.user_note}".strip(),
        )
        if goal:
            _add_message(
                db,
                approval.user_id,
                approval.project_id,
                approval.goal_id,
                approval.step_num,
                "user",
                f"Rejected `{approval.action_type}` on `{approval.target}`. {approval.user_note}".strip(),
                action_summary="REJECTED",
            )
            if goal.status == "awaiting_approval":
                goal.status = "limit_reached" if goal.steps_used >= goal.max_steps else "running"
                goal.updated_at = now

    db.commit()
    db.refresh(approval)
    return approval
