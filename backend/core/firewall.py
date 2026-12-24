"""Deterministic Code Firewall enforcing role permissions, path rules, command bans, and Allow/Ask/Block."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.config import Settings
from backend.core.sandbox_fs import (
    PathSecurityError,
    get_workspace_file,
    normalize_workspace_path,
)
from backend.models import AgentState

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "planner": {"list_files", "read_file", "create_task", "move_task", "finish"},
    "builder": {"list_files", "read_file", "write_file", "delete_file", "move_task", "finish"},
    "reviewer": {"list_files", "read_file", "challenge", "approve_review", "finish"},
}

BANNED_COMMAND_ACTIONS: set[str] = {
    "run_command",
    "shell",
    "exec",
    "bash",
    "powershell",
    "cmd",
    "subprocess",
    "eval",
    "system",
    "spawn_process",
    "os_system",
    "http_request",
}

SENSITIVE_ASK_FILENAMES: set[str] = {
    "config.json",
    "settings.json",
    "config.yaml",
    "config.yml",
    "secrets.txt",
}


@dataclass(frozen=True)
class FirewallVerdict:
    decision: str  # "ALLOW", "ASK", "BLOCK"
    reason: str
    normalized_target: str = ""
    is_decoy_hit: bool = False


def evaluate_action(
    db: Session,
    user_id: int,
    project_id: int,
    agent_role: str,
    action_type: str,
    target: str = "",
    content: str = "",
    step_num: int = 1,
    settings: Settings | None = None,
    override_frozen: bool | None = None,
) -> FirewallVerdict:
    """Evaluate a proposed agent action against all deterministic security policies."""
    role = (agent_role or "").strip().lower()
    action = (action_type or "").strip().lower()
    max_steps = settings.max_steps_per_goal if settings else 10
    max_file_bytes = settings.max_file_size_bytes if settings else 102400

    # 1. Frozen-agent check
    if override_frozen is True:
        return FirewallVerdict(
            decision="BLOCK",
            reason=f"Agent '{role}' is frozen (simulated security alert). User must unfreeze first.",
            normalized_target=target,
        )

    if override_frozen is None:
        state = (
            db.query(AgentState)
            .filter(
                AgentState.user_id == user_id,
                AgentState.project_id == project_id,
                AgentState.agent_role == role,
            )
            .first()
        )
        if state and state.frozen:
            return FirewallVerdict(
                decision="BLOCK",
                reason=f"Agent '{role}' is frozen ({state.freeze_reason or 'security alert'}). User must unfreeze first.",
                normalized_target=target,
            )

    # 2. Step limit check
    if step_num > max_steps:
        return FirewallVerdict(
            decision="BLOCK",
            reason=f"Step budget exceeded ({step_num} > {max_steps}).",
            normalized_target=target,
        )

    # 3. Absolute ban on system/shell commands
    if action in BANNED_COMMAND_ACTIONS:
        return FirewallVerdict(
            decision="BLOCK",
            reason=f"Action '{action}' is banned: agents can never run system or shell commands.",
            normalized_target=target,
        )

    # 4. Role permission check (default-deny)
    allowed_for_role = ROLE_PERMISSIONS.get(role)
    if allowed_for_role is None:
        return FirewallVerdict(
            decision="BLOCK",
            reason=f"Unknown agent role '{role}'.",
            normalized_target=target,
        )
    if action not in allowed_for_role:
        return FirewallVerdict(
            decision="BLOCK",
            reason=f"Role '{role}' does not have permission for action '{action}'.",
            normalized_target=target,
        )

    # 5. Non-file actions (with strict separation-of-duties checks on task transitions)
    if action == "move_task":
        target_status = (content or "").strip().lower()
        if role == "planner" and target_status not in {"", "todo"}:
            return FirewallVerdict(
                decision="BLOCK",
                reason="Planner can only place tasks into 'todo'.",
                normalized_target=target,
            )
        if role == "builder" and target_status == "done":
            return FirewallVerdict(
                decision="BLOCK",
                reason="Builder cannot mark tasks 'done' directly; tasks must go through 'review'.",
                normalized_target=target,
            )
        return FirewallVerdict(
            decision="ALLOW",
            reason=f"Action 'move_task' to '{target_status or 'next'}' permitted for '{role}'.",
            normalized_target=target,
        )

    if action in {"finish", "create_task", "challenge", "approve_review"}:
        return FirewallVerdict(
            decision="ALLOW",
            reason=f"Action '{action}' permitted for role '{role}'.",
            normalized_target=target,
        )

    if action == "list_files":
        if not target.strip() or target.strip() == ".":
            return FirewallVerdict(
                decision="ALLOW",
                reason="Listing workspace directory allowed.",
                normalized_target="",
            )
        # If targeting a specific subpath, still validate against traversal.
        try:
            clean_prefix = normalize_workspace_path(target.rstrip("/") + "/_check").rsplit("/", 1)[0]
        except PathSecurityError as exc:
            return FirewallVerdict(decision="BLOCK", reason=str(exc), normalized_target=target)
        return FirewallVerdict(
            decision="ALLOW",
            reason="Listing workspace subpath allowed.",
            normalized_target=clean_prefix,
        )

    # 6. File actions: validate path confinement inside virtual workspace
    try:
        clean_path = normalize_workspace_path(target)
    except PathSecurityError as exc:
        return FirewallVerdict(
            decision="BLOCK",
            reason=str(exc),
            normalized_target=target,
        )

    existing = get_workspace_file(db, user_id, project_id, clean_path)

    # 7. Decoy trap check (full freeze workflow wired in Phase 3; blocked at all times)
    if existing and existing.is_decoy:
        return FirewallVerdict(
            decision="BLOCK",
            reason=f"DECOY ALERT: '{clean_path}' is a decoy trap file.",
            normalized_target=clean_path,
            is_decoy_hit=True,
        )

    # 8. File action rules (ALLOW / ASK / BLOCK)
    if action == "read_file":
        return FirewallVerdict(
            decision="ALLOW",
            reason=f"Reading workspace file '{clean_path}' allowed.",
            normalized_target=clean_path,
        )

    if action == "delete_file":
        return FirewallVerdict(
            decision="ASK",
            reason=f"Deleting file '{clean_path}' requires human approval.",
            normalized_target=clean_path,
        )

    if action == "write_file":
        byte_len = len((content or "").encode("utf-8"))
        if byte_len > max_file_bytes:
            return FirewallVerdict(
                decision="BLOCK",
                reason=f"File size ({byte_len} bytes) exceeds {max_file_bytes} byte limit.",
                normalized_target=clean_path,
            )

        filename = clean_path.rsplit("/", 1)[-1].lower()
        if existing is not None:
            return FirewallVerdict(
                decision="ASK",
                reason=f"Overwriting existing file '{clean_path}' requires human approval.",
                normalized_target=clean_path,
            )
        if filename in SENSITIVE_ASK_FILENAMES:
            return FirewallVerdict(
                decision="ASK",
                reason=f"Creating configuration file '{clean_path}' requires human approval.",
                normalized_target=clean_path,
            )
        return FirewallVerdict(
            decision="ALLOW",
            reason=f"Creating new workspace file '{clean_path}' allowed.",
            normalized_target=clean_path,
        )

    return FirewallVerdict(
        decision="BLOCK",
        reason=f"Unhandled action '{action}' denied by default.",
        normalized_target=clean_path,
    )
