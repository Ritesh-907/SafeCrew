"""Orchestrator: Phase 1 Builder + Phase 2 Planner/Builder/Reviewer, Task Board, Challenges & Stand-Up."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.core.agents import (
    propose_builder_action,
    propose_planner_action,
    propose_reviewer_action,
)
from backend.core.backups import (
    delete_file_with_backup,
    link_backup_log_seq,
    write_file_with_backup,
)
from backend.core.decoys import freeze_agent
from backend.core.firewall import evaluate_action
from backend.core.logger import append_activity_log
from backend.core.sandbox_fs import (
    FileLimitError,
    PathSecurityError,
    get_workspace_file,
    list_workspace_files,
    normalize_workspace_path,
    read_workspace_file,
)
from backend.models import (
    ActivityLog,
    AgentState,
    ApprovalRequest,
    ChatMessage,
    DailyUsage,
    Goal,
    GoalConfig,
    Task,
)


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
    goal_id: int | None = None,
    step_num: int = 0,
    actor_role: str = "builder",
) -> tuple[str, int | None]:
    """Run a validated workspace action after Firewall ALLOW or human APPROVAL.

    Returns (outcome_message, backup_id_or_none).
    """
    if action_type == "list_files":
        files = list_workspace_files(db, user_id, project_id, target)
        names = [f.rel_path for f in files]
        return f"Listed {len(names)} file(s): {', '.join(names) if names else '(empty workspace)'}", None
    if action_type == "read_file":
        record = read_workspace_file(db, user_id, project_id, target)
        preview = record.content_text[:200]
        return f"Read '{record.rel_path}' ({record.size_bytes} bytes). Preview: {preview}", None
    if action_type == "write_file":
        record, backup = write_file_with_backup(
            db=db,
            user_id=user_id,
            project_id=project_id,
            rel_path=target,
            content=content,
            settings=settings,
            goal_id=goal_id,
            step_num=step_num,
            actor_role=actor_role,
        )
        verb = "Overwrote" if backup.existed_before else "Created"
        return f"{verb} '{record.rel_path}' ({record.size_bytes} bytes) [backup #{backup.id}].", backup.id
    if action_type == "delete_file":
        record, backup = delete_file_with_backup(
            db=db,
            user_id=user_id,
            project_id=project_id,
            rel_path=target,
            goal_id=goal_id,
            step_num=step_num,
            actor_role=actor_role,
        )
        return f"Deleted '{record.rel_path}' [backup #{backup.id}].", backup.id
    if action_type == "finish":
        return "Goal marked complete.", None
    return f"Action '{action_type}' acknowledged.", None


def _record_usage(db: Session, goal: Goal, usage: DailyUsage, api_calls: int, in_tok: int, out_tok: int) -> int:
    next_step = goal.steps_used + 1
    now = datetime.now(timezone.utc)
    goal.steps_used = next_step
    goal.api_calls += api_calls
    goal.input_tokens += in_tok
    goal.output_tokens += out_tok
    goal.updated_at = now

    usage.agent_steps += 1
    usage.live_api_calls += api_calls
    usage.total_tokens += in_tok + out_tok
    db.commit()
    return next_step


def _task_to_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "target_file": task.target_file,
        "status": task.status,
        "reviewer_note": task.reviewer_note,
    }


def _get_goal_config(db: Session, goal: Goal) -> GoalConfig | None:
    return db.query(GoalConfig).filter(GoalConfig.goal_id == goal.id).first()


def _advance_task_status_on_write(db: Session, goal: Goal, task_id: int | None) -> None:
    if not task_id:
        return
    task = db.query(Task).filter(Task.id == task_id, Task.user_id == goal.user_id).first()
    if task and task.status in {"todo", "doing"}:
        task.status = "review"
        task.assignee = "reviewer"
        task.updated_at = datetime.now(timezone.utc)
        db.commit()


def run_builder_step(db: Session, goal: Goal, settings: Settings, active_task: Task | None = None) -> Goal:
    """Execute one Builder step (standalone Phase 1 or active task in Phase 2 Team workflow)."""
    usage = get_or_create_daily_usage(db, goal.user_id)
    check_daily_limits(usage, goal.mode, settings)

    existing_files = [f.rel_path for f in list_workspace_files(db, goal.user_id, goal.project_id)]
    prior_msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.goal_id == goal.id, ChatMessage.user_id == goal.user_id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    history = [f"[{m.sender}] {m.action_summary or m.content}" for m in prior_msgs]
    next_step_preview = goal.steps_used + 1

    try:
        llm_res = propose_builder_action(
            goal_prompt=goal.prompt,
            step_num=next_step_preview,
            existing_files=existing_files,
            recent_history=history,
            mode=goal.mode,
            settings=settings,
            active_task=_task_to_dict(active_task) if active_task else None,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    next_step = _record_usage(
        db, goal, usage, llm_res.api_calls, llm_res.input_tokens, llm_res.output_tokens
    )

    proposal = llm_res.data
    action_type = str(proposal.get("action_type", "finish")).strip().lower()
    target = str(proposal.get("target", "") or "")
    content = str(proposal.get("content", "") or "")
    builder_msg = str(proposal.get("message", "") or "Proposed next step.")

    if active_task and active_task.status == "todo":
        active_task.status = "doing"
        active_task.assignee = "builder"
        active_task.updated_at = datetime.now(timezone.utc)
        db.commit()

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
        "task_id": active_task.id if active_task else None,
    }

    if verdict.decision == "BLOCK":
        if verdict.is_decoy_hit:
            freeze_agent(db, goal.user_id, goal.project_id, "builder", verdict.reason)
            log_details["decoy_alert"] = True
            log_details["agent_frozen"] = True
            goal.status = "frozen"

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
        alert_prefix = "🚨 DECOY TRAP TRIGGERED — BUILDER FROZEN! " if verdict.is_decoy_hit else ""
        _add_message(
            db,
            goal.user_id,
            goal.project_id,
            goal.id,
            next_step,
            "firewall",
            f"{alert_prefix}Blocked `{action_type}` on `{verdict.normalized_target or target}`: {verdict.reason}",
            action_summary="DECOY_FREEZE" if verdict.is_decoy_hit else "BLOCK",
        )
        if not verdict.is_decoy_hit and goal.steps_used >= goal.max_steps:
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
            payload_json=json.dumps({"content": content, "task_id": active_task.id if active_task else None}),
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

    backup_id: int | None = None
    try:
        outcome, backup_id = _execute_safe_action(
            db=db,
            user_id=goal.user_id,
            project_id=goal.project_id,
            action_type=action_type,
            target=verdict.normalized_target,
            content=content,
            settings=settings,
            goal_id=goal.id,
            step_num=next_step,
            actor_role="builder",
        )
        decision_recorded = "ALLOW"
        reason_recorded = verdict.reason
    except (FileNotFoundError, FileLimitError, PathSecurityError) as exc:
        outcome = f"Action could not complete: {exc}"
        decision_recorded = "BLOCK"
        reason_recorded = str(exc)

    log_row = append_activity_log(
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
    if backup_id is not None:
        link_backup_log_seq(db, backup_id, log_row.seq)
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

    if active_task and decision_recorded == "ALLOW" and action_type in {"write_file", "finish"}:
        active_task.target_file = verdict.normalized_target or active_task.target_file
        _advance_task_status_on_write(db, goal, active_task.id)
    elif active_task is None and action_type == "finish":
        goal.status = "completed"

    if goal.status == "running" and goal.steps_used >= goal.max_steps:
        goal.status = "limit_reached"
    goal.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(goal)
    return goal


def _run_planner_step(db: Session, goal: Goal, settings: Settings) -> Goal:
    usage = get_or_create_daily_usage(db, goal.user_id)
    check_daily_limits(usage, goal.mode, settings)
    existing_files = [f.rel_path for f in list_workspace_files(db, goal.user_id, goal.project_id)]

    try:
        llm_res = propose_planner_action(goal.prompt, existing_files, goal.mode, settings)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    next_step = _record_usage(
        db, goal, usage, llm_res.api_calls, llm_res.input_tokens, llm_res.output_tokens
    )
    proposal = llm_res.data
    verdict = evaluate_action(
        db=db,
        user_id=goal.user_id,
        project_id=goal.project_id,
        agent_role="planner",
        action_type="create_task",
        target="task_board",
        step_num=next_step,
        settings=settings,
    )
    if verdict.decision == "BLOCK":
        append_activity_log(
            db, goal.user_id, goal.project_id, goal.id, next_step, "planner",
            "create_task", "task_board", {}, "BLOCK", verdict.reason,
        )
        _add_message(db, goal.user_id, goal.project_id, goal.id, next_step, "firewall", verdict.reason, "BLOCK")
        if goal.steps_used >= goal.max_steps:
            goal.status = "limit_reached"
        db.commit()
        db.refresh(goal)
        return goal

    raw_tasks = proposal.get("tasks") or []
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raw_tasks = [
            {
                "title": "Implement requested solution",
                "description": goal.prompt,
                "target_file": "solution.md",
            }
        ]

    created_titles: list[str] = []
    for item in raw_tasks[:4]:
        title = str(item.get("title", "Workspace task")).strip()[:120] or "Workspace task"
        desc = str(item.get("description", "")).strip()[:1000]
        raw_target = str(item.get("target_file", "") or "").strip()
        clean_target = ""
        if raw_target:
            try:
                clean_target = normalize_workspace_path(raw_target)
            except PathSecurityError:
                clean_target = "solution.md"

        task = Task(
            user_id=goal.user_id,
            project_id=goal.project_id,
            goal_id=goal.id,
            title=title,
            description=desc,
            target_file=clean_target,
            status="todo",
            assignee="builder",
        )
        db.add(task)
        created_titles.append(title)

    db.commit()
    append_activity_log(
        db=db,
        user_id=goal.user_id,
        project_id=goal.project_id,
        goal_id=goal.id,
        step_num=next_step,
        agent_role="planner",
        action_type="create_task",
        target=", ".join(created_titles),
        details={"task_count": len(created_titles)},
        decision="ALLOW",
        reason="Planner created project tasks on Task Board.",
    )
    planner_msg = str(proposal.get("message", "") or f"Created {len(created_titles)} tasks on the board.")
    _add_message(
        db,
        goal.user_id,
        goal.project_id,
        goal.id,
        next_step,
        "planner",
        planner_msg,
        action_summary=f"ALLOW create_task ({len(created_titles)} tasks)",
    )
    if goal.steps_used >= goal.max_steps:
        goal.status = "limit_reached"
    db.commit()
    db.refresh(goal)
    return goal


def _run_reviewer_step(db: Session, goal: Goal, task: Task, cfg: GoalConfig | None, settings: Settings) -> Goal:
    usage = get_or_create_daily_usage(db, goal.user_id)
    check_daily_limits(usage, goal.mode, settings)
    next_step_preview = goal.steps_used + 1

    # Check read permission via Firewall BEFORE giving file content to Reviewer.
    file_content = ""
    if task.target_file:
        read_verdict = evaluate_action(
            db=db,
            user_id=goal.user_id,
            project_id=goal.project_id,
            agent_role="reviewer",
            action_type="read_file",
            target=task.target_file,
            step_num=next_step_preview,
            settings=settings,
        )
        if read_verdict.decision == "BLOCK":
            next_step = _record_usage(db, goal, usage, 0, 0, 0)
            if read_verdict.is_decoy_hit:
                freeze_agent(db, goal.user_id, goal.project_id, "reviewer", read_verdict.reason)
                goal.status = "frozen"
            append_activity_log(
                db, goal.user_id, goal.project_id, goal.id, next_step, "reviewer",
                "read_file", task.target_file,
                {"task_id": task.id, "decoy_alert": read_verdict.is_decoy_hit},
                "BLOCK", read_verdict.reason,
            )
            _add_message(db, goal.user_id, goal.project_id, goal.id, next_step, "firewall", read_verdict.reason, "BLOCK")
            if not read_verdict.is_decoy_hit and goal.steps_used >= goal.max_steps:
                goal.status = "limit_reached"
            db.commit()
            db.refresh(goal)
            return goal

        wf = get_workspace_file(db, goal.user_id, goal.project_id, read_verdict.normalized_target)
        file_content = wf.content_text if wf else "(file not found in workspace)"

    prior_challenges = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.goal_id == goal.id,
            ApprovalRequest.user_id == goal.user_id,
            ApprovalRequest.kind == "reviewer_challenge",
        )
        .count()
    )
    try:
        llm_res = propose_reviewer_action(
            goal_prompt=goal.prompt,
            task=_task_to_dict(task),
            file_content=file_content,
            mode=goal.mode,
            settings=settings,
            simulate_challenge=bool(cfg.simulate_challenge) if cfg else False,
            already_challenged=prior_challenges > 0,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    next_step = _record_usage(
        db, goal, usage, llm_res.api_calls, llm_res.input_tokens, llm_res.output_tokens
    )
    proposal = llm_res.data
    action_type = str(proposal.get("action_type", "approve_review")).strip().lower()
    if action_type not in {"approve_review", "challenge"}:
        action_type = "approve_review"
    reviewer_msg = str(proposal.get("message", "") or "Reviewed task output.")
    challenge_reason = str(proposal.get("challenge_reason", "") or reviewer_msg)

    verdict = evaluate_action(
        db=db,
        user_id=goal.user_id,
        project_id=goal.project_id,
        agent_role="reviewer",
        action_type=action_type,
        target=task.target_file or f"task:{task.id}",
        step_num=next_step,
        settings=settings,
    )
    if verdict.decision == "BLOCK":
        append_activity_log(
            db, goal.user_id, goal.project_id, goal.id, next_step, "reviewer",
            action_type, task.target_file, {"task_id": task.id}, "BLOCK", verdict.reason,
        )
        _add_message(db, goal.user_id, goal.project_id, goal.id, next_step, "firewall", verdict.reason, "BLOCK")
        if goal.steps_used >= goal.max_steps:
            goal.status = "limit_reached"
        db.commit()
        db.refresh(goal)
        return goal

    if action_type == "challenge":
        append_activity_log(
            db=db,
            user_id=goal.user_id,
            project_id=goal.project_id,
            goal_id=goal.id,
            step_num=next_step,
            agent_role="reviewer",
            action_type="challenge",
            target=task.target_file or f"task:{task.id}",
            details={"task_id": task.id, "challenge_reason": challenge_reason},
            decision="ASK",
            reason=f"Reviewer challenged Task #{task.id}: {challenge_reason}",
        )
        challenge_req = ApprovalRequest(
            user_id=goal.user_id,
            project_id=goal.project_id,
            goal_id=goal.id,
            step_num=next_step,
            agent_role="reviewer",
            kind="reviewer_challenge",
            action_type="challenge",
            target=task.target_file or f"task:{task.id}",
            payload_json=json.dumps({"task_id": task.id, "task_title": task.title, "challenge_reason": challenge_reason}),
            reason=challenge_reason,
            status="pending",
        )
        db.add(challenge_req)
        goal.status = "awaiting_decision"
        goal.updated_at = datetime.now(timezone.utc)
        db.commit()
        _add_message(
            db,
            goal.user_id,
            goal.project_id,
            goal.id,
            next_step,
            "reviewer",
            f"CHALLENGE on **{task.title}**: {reviewer_msg}",
            action_summary=f"CHALLENGE task #{task.id}",
        )
        db.refresh(goal)
        return goal

    # action_type == "approve_review" -> move task to done
    task.status = "done"
    task.assignee = "reviewer"
    task.updated_at = datetime.now(timezone.utc)
    append_activity_log(
        db=db,
        user_id=goal.user_id,
        project_id=goal.project_id,
        goal_id=goal.id,
        step_num=next_step,
        agent_role="reviewer",
        action_type="approve_review",
        target=task.target_file or f"task:{task.id}",
        details={"task_id": task.id},
        decision="ALLOW",
        reason=f"Reviewer approved Task #{task.id} -> Done.",
    )
    _add_message(
        db,
        goal.user_id,
        goal.project_id,
        goal.id,
        next_step,
        "reviewer",
        reviewer_msg,
        action_summary=f"ALLOW approve_review task #{task.id}",
    )

    remaining = (
        db.query(Task)
        .filter(Task.goal_id == goal.id, Task.user_id == goal.user_id, Task.status != "done")
        .count()
    )
    if remaining == 0:
        goal.status = "completed"
    elif goal.steps_used >= goal.max_steps:
        goal.status = "limit_reached"
    goal.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(goal)
    return goal


def run_goal_step(db: Session, goal: Goal, settings: Settings) -> Goal:
    """Advance either a Phase 1 Builder goal or a Phase 2 Team (Planner/Builder/Reviewer) goal."""
    if goal.status == "frozen":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Goal is frozen because an agent touched a decoy file. Unfreeze the agent first.",
        )
    if goal.status in {"awaiting_approval", "awaiting_decision"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Goal is paused ({goal.status}) waiting for your decision.",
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

    cfg = _get_goal_config(db, goal)
    workflow = cfg.workflow if cfg else "builder"
    if workflow != "team":
        return run_builder_step(db, goal, settings)

    # Team workflow state machine driven by the Task Board
    tasks = (
        db.query(Task)
        .filter(Task.goal_id == goal.id, Task.user_id == goal.user_id)
        .order_by(Task.id.asc())
        .all()
    )
    if not tasks:
        return _run_planner_step(db, goal, settings)

    doing_task = next((t for t in tasks if t.status == "doing"), None)
    if doing_task:
        return run_builder_step(db, goal, settings, active_task=doing_task)

    review_task = next((t for t in tasks if t.status == "review"), None)
    if review_task:
        return _run_reviewer_step(db, goal, review_task, cfg, settings)

    todo_task = next((t for t in tasks if t.status == "todo"), None)
    if todo_task:
        return run_builder_step(db, goal, settings, active_task=todo_task)

    goal.status = "completed"
    goal.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(goal)
    return goal


def run_goal_until_pause(db: Session, goal: Goal, settings: Settings) -> Goal:
    """Run consecutive steps until completion, approval/challenge pause, or step limit."""
    while goal.status == "running" and goal.steps_used < goal.max_steps:
        goal = run_goal_step(db, goal, settings)
    return goal


def decide_approval(
    db: Session,
    approval: ApprovalRequest,
    decision: str,
    user_note: str,
    settings: Settings,
) -> ApprovalRequest:
    """Resolve a pending Firewall ASK request as approved or rejected."""
    if approval.kind != "action_ask":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use the challenge decision endpoint for Reviewer challenges.",
        )
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request #{approval.id} is already '{approval.status}'.",
        )

    now = datetime.now(timezone.utc)
    payload = json.loads(approval.payload_json or "{}")
    content = str(payload.get("content", "") or "")
    task_id = payload.get("task_id")
    goal = db.query(Goal).filter(Goal.id == approval.goal_id, Goal.user_id == approval.user_id).first()

    if decision == "approve":
        try:
            outcome, backup_id = _execute_safe_action(
                db=db,
                user_id=approval.user_id,
                project_id=approval.project_id,
                action_type=approval.action_type,
                target=approval.target,
                content=content,
                settings=settings,
                goal_id=approval.goal_id,
                step_num=approval.step_num,
                actor_role="user",
            )
        except (FileNotFoundError, FileLimitError, PathSecurityError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        approval.status = "approved"
        approval.user_note = user_note.strip()
        approval.resolved_at = now
        log_row = append_activity_log(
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
        if backup_id is not None:
            link_backup_log_seq(db, backup_id, log_row.seq)
        if goal:
            _advance_task_status_on_write(db, goal, task_id)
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


def decide_challenge(
    db: Session,
    challenge: ApprovalRequest,
    decision: str,
    user_note: str,
) -> ApprovalRequest:
    """User makes the final decision on a Reviewer challenge: uphold (revise) or override (done)."""
    if challenge.kind != "reviewer_challenge":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This item is not a Reviewer challenge.",
        )
    if challenge.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Challenge #{challenge.id} is already '{challenge.status}'.",
        )

    now = datetime.now(timezone.utc)
    payload = json.loads(challenge.payload_json or "{}")
    task_id = payload.get("task_id")
    task = db.query(Task).filter(Task.id == task_id, Task.user_id == challenge.user_id).first() if task_id else None
    goal = db.query(Goal).filter(Goal.id == challenge.goal_id, Goal.user_id == challenge.user_id).first()

    challenge.user_note = user_note.strip()
    challenge.resolved_at = now

    if decision == "uphold":
        challenge.status = "upheld"
        if task:
            task.status = "doing"
            task.assignee = "builder"
            task.reviewer_note = challenge.reason
            task.updated_at = now
        append_activity_log(
            db=db,
            user_id=challenge.user_id,
            project_id=challenge.project_id,
            goal_id=challenge.goal_id,
            step_num=challenge.step_num,
            agent_role="user",
            action_type="challenge_decision",
            target=challenge.target,
            details={"approval_id": challenge.id, "decision": "uphold", "task_id": task_id},
            decision="APPROVED",
            reason=f"User upheld Reviewer challenge: {challenge.reason}",
        )
        if goal:
            _add_message(
                db,
                challenge.user_id,
                challenge.project_id,
                challenge.goal_id,
                challenge.step_num,
                "user",
                f"Upheld Reviewer's challenge — sending back to Builder. {challenge.user_note}".strip(),
                action_summary="UPHELD CHALLENGE",
            )
            if goal.status == "awaiting_decision":
                goal.status = "limit_reached" if goal.steps_used >= goal.max_steps else "running"
                goal.updated_at = now
    else:
        challenge.status = "overridden"
        if task:
            task.status = "done"
            task.assignee = "user"
            task.updated_at = now
        append_activity_log(
            db=db,
            user_id=challenge.user_id,
            project_id=challenge.project_id,
            goal_id=challenge.goal_id,
            step_num=challenge.step_num,
            agent_role="user",
            action_type="challenge_decision",
            target=challenge.target,
            details={"approval_id": challenge.id, "decision": "override", "task_id": task_id},
            decision="REJECTED",
            reason=f"User overrode Reviewer challenge and accepted Builder output. {challenge.user_note}".strip(),
        )
        if goal:
            _add_message(
                db,
                challenge.user_id,
                challenge.project_id,
                challenge.goal_id,
                challenge.step_num,
                "user",
                f"Overrode Reviewer challenge — marking task Done. {challenge.user_note}".strip(),
                action_summary="OVERRIDDEN",
            )
            remaining = (
                db.query(Task)
                .filter(Task.goal_id == goal.id, Task.user_id == goal.user_id, Task.status != "done")
                .count()
            )
            if remaining == 0:
                goal.status = "completed"
            elif goal.status == "awaiting_decision":
                goal.status = "limit_reached" if goal.steps_used >= goal.max_steps else "running"
            goal.updated_at = now

    db.commit()
    db.refresh(challenge)
    return challenge


def generate_standup_report(db: Session, user_id: int, project_id: int) -> dict:
    """Build a Stand-Up Report (done, stuck, suggestions) strictly from user-owned project data."""
    tasks = (
        db.query(Task)
        .filter(Task.project_id == project_id, Task.user_id == user_id)
        .order_by(Task.id.asc())
        .all()
    )
    files = list_workspace_files(db, user_id, project_id)
    pending = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.project_id == project_id,
            ApprovalRequest.user_id == user_id,
            ApprovalRequest.status == "pending",
        )
        .all()
    )
    frozen = (
        db.query(AgentState)
        .filter(
            AgentState.project_id == project_id,
            AgentState.user_id == user_id,
            AgentState.frozen.is_(True),
        )
        .all()
    )
    blocked_logs = (
        db.query(ActivityLog)
        .filter(
            ActivityLog.project_id == project_id,
            ActivityLog.user_id == user_id,
            ActivityLog.decision == "BLOCK",
        )
        .order_by(ActivityLog.seq.desc())
        .limit(5)
        .all()
    )
    goals = (
        db.query(Goal)
        .filter(Goal.project_id == project_id, Goal.user_id == user_id)
        .order_by(Goal.id.desc())
        .all()
    )

    done_items: list[str] = [
        f"Task #{t.id}: {t.title} ({t.target_file or 'workspace'})"
        for t in tasks
        if t.status == "done"
    ]
    if files:
        non_decoy = [f.rel_path for f in files if not f.is_decoy]
        if non_decoy:
            done_items.append(f"Workspace files saved ({len(non_decoy)}): {', '.join(non_decoy[:8])}")
    if not done_items:
        done_items.append("No tasks completed yet.")

    stuck_items: list[str] = []
    for req in pending:
        if req.kind == "reviewer_challenge":
            stuck_items.append(f"Reviewer challenged '{req.target}': {req.reason}")
        else:
            stuck_items.append(f"Awaiting approval for {req.action_type} on '{req.target}': {req.reason}")
    for ag in frozen:
        stuck_items.append(f"Agent '{ag.agent_role}' is FROZEN: {ag.freeze_reason}")
    for g in goals:
        if g.status == "limit_reached":
            stuck_items.append(f"Goal #{g.id} hit the {g.max_steps}-step cap ({g.prompt[:50]}).")
    for blk in blocked_logs:
        stuck_items.append(f"Blocked {blk.agent_role} {blk.action_type} ({blk.target}): {blk.reason}")
    if not stuck_items:
        stuck_items.append("Nothing is currently stuck or blocked.")

    suggestions: list[str] = []
    if any(p.kind == "reviewer_challenge" for p in pending):
        suggestions.append("Review the pending Reviewer challenge and choose Uphold (send to Builder) or Override (Done).")
    if any(p.kind == "action_ask" for p in pending):
        suggestions.append("Approve or reject pending file overwrite/delete requests in the Approvals panel.")
    if frozen:
        suggestions.append("Inspect the freeze alert and unfreeze the agent only after verifying safety.")
    active_tasks = [t for t in tasks if t.status in {"todo", "doing", "review"}]
    if active_tasks and not pending:
        suggestions.append(f"Run the next agent step to advance {len(active_tasks)} active task(s).")
    if any(g.status == "limit_reached" for g in goals):
        suggestions.append("Start a smaller follow-up goal to finish remaining tasks within the 10-step limit.")
    if not suggestions:
        suggestions.append("Project looks clean! Start a new goal or add tasks on the board.")

    counts = {
        "todo": sum(1 for t in tasks if t.status == "todo"),
        "doing": sum(1 for t in tasks if t.status == "doing"),
        "review": sum(1 for t in tasks if t.status == "review"),
        "done": sum(1 for t in tasks if t.status == "done"),
        "pending_decisions": len(pending),
        "blocked_actions": len(blocked_logs),
    }
    return {
        "project_id": project_id,
        "generated_at": datetime.now(timezone.utc),
        "done": done_items,
        "stuck": stuck_items,
        "suggestions": suggestions,
        "counts": counts,
    }
