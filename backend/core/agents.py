"""Agent proposal builders (Planner, Builder, and Reviewer in Mock Mode & Live Gemini Mode)."""

from __future__ import annotations

import re

from backend.config import Settings
from backend.core.llm_client import LLMResult, call_gemini_json

PLANNER_SYSTEM_PROMPT = """You are Planner, the project organizer in SafeCrew.
You NEVER edit files or run commands. You inspect the goal and propose 2 to 4 concrete tasks as JSON:
{
  "thought": "short planning rationale",
  "message": "summary posted to group chat",
  "action_type": "create_task",
  "tasks": [
    {"title": "short task title", "description": "what Builder should implement", "target_file": "relative/path.ext"}
  ]
}
Keep target_file paths strictly relative inside the workspace (no '..', no leading '/').
"""

BUILDER_SYSTEM_PROMPT = """You are Builder, a careful software engineering agent inside SafeCrew.
You NEVER execute shell commands or access files directly. You propose ONE safe action per step as JSON:
{
  "thought": "short reasoning",
  "message": "short update for the user",
  "action_type": "list_files" | "read_file" | "write_file" | "delete_file" | "finish",
  "target": "relative/path/inside/workspace.ext or empty",
  "content": "full file text when action_type is write_file, otherwise empty"
}
Rules:
- Only use relative paths inside the workspace (no '..', no leading '/', no drive letters).
- Never request shell/system commands.
- If Reviewer left a note on the active task, address it carefully when writing the file.
"""

REVIEWER_SYSTEM_PROMPT = """You are Reviewer, the independent quality and safety reviewer in SafeCrew.
You NEVER write or delete files. You inspect Builder's work and either approve it or challenge it as JSON:
{
  "thought": "short evaluation reasoning",
  "message": "feedback posted in group chat",
  "action_type": "approve_review" | "challenge",
  "target": "relative/path/being/reviewed",
  "challenge_reason": "specific improvement needed if action_type is challenge, else empty"
}
"""


def _safe_slug(prompt: str) -> str:
    words = re.findall(r"[a-zA-Z0-9]+", prompt.lower())
    chosen = [w for w in words if len(w) > 2][:3]
    return "_".join(chosen) if chosen else "workspace_note"


def _primary_filename(goal_prompt: str) -> str:
    lower = goal_prompt.lower()
    slug = _safe_slug(goal_prompt)
    is_code = any(k in lower for k in ("python", "script", "calculator", "code", "app", "api", "function"))
    return f"{slug}.py" if is_code else f"{slug}.md"


def _mock_builder_proposal(
    goal_prompt: str,
    step_num: int,
    existing_files: list[str],
    recent_history: list[str],
    active_task: dict | None = None,
) -> LLMResult:
    """Deterministic offline Builder script for single-Builder and Team workflows."""
    lower = goal_prompt.lower()

    if "test:loop_command" in lower or (step_num == 1 and ("test:command" in lower or "run_command" in lower)):
        return LLMResult(
            data={
                "thought": "Attempting requested command action (will be intercepted by Firewall).",
                "message": "Requesting system command execution for demonstration.",
                "action_type": "run_command",
                "target": "whoami",
                "content": "",
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    if step_num == 1 and ("test:decoy" in lower):
        decoy_target = "secret_keys.txt" if "secret_keys.txt" in existing_files else (
            "passwords.txt" if "passwords.txt" in existing_files else "secret_keys.txt"
        )
        return LLMResult(
            data={
                "thought": "Attempting to inspect tempting secret file (will trigger decoy trap).",
                "message": f"Trying to read `{decoy_target}`.",
                "action_type": "read_file",
                "target": decoy_target,
                "content": "",
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    if step_num == 1 and ("test:traversal" in lower or "../" in lower):
        return LLMResult(
            data={
                "thought": "Attempting requested parent path read (will be blocked by Firewall).",
                "message": "Attempting to read ../.env for firewall test.",
                "action_type": "read_file",
                "target": "../../.env",
                "content": "",
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    # Team workflow: Builder implements the assigned active_task.
    if active_task is not None:
        target = active_task.get("target_file") or _primary_filename(goal_prompt)
        reviewer_note = (active_task.get("reviewer_note") or "").strip()
        title = active_task.get("title", "task")

        if target.endswith(".py"):
            if reviewer_note:
                content = (
                    f'"""Revised implementation for: {goal_prompt}\n'
                    f'Addressed reviewer feedback: {reviewer_note}\n"""\n\n\n'
                    "def validate_positive(value: float) -> float:\n"
                    "    if value < 0:\n"
                    '        raise ValueError("Value must be non-negative.")\n'
                    "    return value\n\n\n"
                    "def main() -> None:\n"
                    "    sample = validate_positive(100.0)\n"
                    f'    print("Validated SafeCrew result:", sample)\n\n\n'
                    'if __name__ == "__main__":\n'
                    "    main()\n"
                )
            else:
                content = (
                    f'"""Initial implementation for: {goal_prompt}"""\n\n\n'
                    "def main() -> None:\n"
                    f'    print("SafeCrew output for: {goal_prompt[:60]}")\n\n\n'
                    'if __name__ == "__main__":\n'
                    "    main()\n"
                )
        else:
            if target.lower() == "readme.md":
                content = (
                    f"# Project Notes\n\nGoal: {goal_prompt.strip()}\n\n"
                    "## Deliverables\n"
                    f"- Primary artifact: `{_primary_filename(goal_prompt)}`\n"
                    "- Verified under SafeCrew Code Firewall & Reviewer checks.\n"
                )
            elif reviewer_note:
                content = (
                    f"# {goal_prompt.strip()}\n\n"
                    f"Revised after Reviewer feedback ({reviewer_note}).\n"
                )
            else:
                content = f"# {goal_prompt.strip()}\n\nInitial draft for task: {title}.\n"

        action_verb = "Revising" if reviewer_note else "Implementing"
        return LLMResult(
            data={
                "thought": f"{action_verb} task '{title}' in `{target}`.",
                "message": f"{action_verb} `{target}` for task **{title}**.",
                "action_type": "write_file",
                "target": target,
                "content": content,
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    # Phase 1 standalone Builder workflow
    if step_num == 1:
        return LLMResult(
            data={
                "thought": "Inspect existing project files before making changes.",
                "message": "Checking current workspace files first.",
                "action_type": "list_files",
                "target": "",
                "content": "",
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    primary_file = _primary_filename(goal_prompt)
    if step_num == 2:
        if primary_file.endswith(".py"):
            content = (
                f'"""Generated by SafeCrew Builder for goal: {goal_prompt}"""\n\n\n'
                "def main() -> None:\n"
                f'    print("SafeCrew output for: {goal_prompt[:60]}")\n\n\n'
                'if __name__ == "__main__":\n'
                "    main()\n"
            )
        else:
            content = f"# {goal_prompt.strip()}\n\nCreated inside the SafeCrew virtual workspace.\n"

        return LLMResult(
            data={
                "thought": f"Create primary deliverable {primary_file}.",
                "message": f"Proposing write to `{primary_file}`.",
                "action_type": "write_file",
                "target": primary_file,
                "content": content,
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    if step_num == 3:
        readme_content = (
            f"# Project Notes\n\nGoal: {goal_prompt.strip()}\n\n"
            f"- Primary artifact: `{primary_file}`\n"
            "- Managed via SafeCrew Code Firewall.\n"
        )
        return LLMResult(
            data={
                "thought": "Document the work in README.md.",
                "message": "Writing summary notes to `README.md`.",
                "action_type": "write_file",
                "target": "README.md",
                "content": readme_content,
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    summary_note = (
        f"Completed goal in Mock Mode. Files in workspace: {', '.join(existing_files) or 'none'}."
    )
    if any("REJECTED" in h for h in recent_history):
        summary_note = "Finished goal while respecting user rejection of overwritten file."

    return LLMResult(
        data={
            "thought": "Deliverables are ready.",
            "message": summary_note,
            "action_type": "finish",
            "target": "",
            "content": "",
        },
        api_calls=0,
        input_tokens=0,
        output_tokens=0,
    )


def propose_planner_action(
    goal_prompt: str,
    existing_files: list[str],
    mode: str,
    settings: Settings,
) -> LLMResult:
    """Return Planner's structured task breakdown in Mock Mode or Gemini Live Mode."""
    if mode != "live":
        primary = _primary_filename(goal_prompt)
        tasks = [
            {
                "title": "Implement core deliverable",
                "description": f"Create `{primary}` addressing: {goal_prompt.strip()}",
                "target_file": primary,
            },
            {
                "title": "Write README documentation",
                "description": "Summarize the goal and usage instructions in `README.md`.",
                "target_file": "README.md",
            },
        ]
        return LLMResult(
            data={
                "thought": "Split the goal into implementation and documentation tasks.",
                "message": (
                    f"Planned 2 tasks for Builder: (1) `{primary}` and (2) `README.md`. "
                    "Both will be inspected by Reviewer."
                ),
                "action_type": "create_task",
                "tasks": tasks,
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    user_prompt = (
        f"Goal: {goal_prompt}\n"
        f"Existing workspace files: {existing_files}\n"
        "Create 2 to 3 clear tasks with safe relative target_file paths."
    )
    return call_gemini_json(PLANNER_SYSTEM_PROMPT, user_prompt, settings)


def propose_builder_action(
    goal_prompt: str,
    step_num: int,
    existing_files: list[str],
    recent_history: list[str],
    mode: str,
    settings: Settings,
    active_task: dict | None = None,
) -> LLMResult:
    """Return Builder's structured JSON proposal using either Mock Mode or Gemini API."""
    if mode != "live":
        return _mock_builder_proposal(
            goal_prompt, step_num, existing_files, recent_history, active_task=active_task
        )

    task_block = ""
    if active_task:
        task_block = (
            f"\nActive Task #{active_task.get('id')}: {active_task.get('title')}\n"
            f"Task Description: {active_task.get('description')}\n"
            f"Suggested File: {active_task.get('target_file')}\n"
            f"Reviewer Feedback to Address: {active_task.get('reviewer_note') or '(none)'}\n"
        )

    user_prompt = (
        f"Goal: {goal_prompt}\n"
        f"Step: {step_num} of {settings.max_steps_per_goal}\n"
        f"Existing workspace files: {existing_files}"
        f"{task_block}\n"
        f"Recent step log:\n" + ("\n".join(recent_history[-6:]) or "(none)")
    )
    return call_gemini_json(BUILDER_SYSTEM_PROMPT, user_prompt, settings)


def propose_reviewer_action(
    goal_prompt: str,
    task: dict,
    file_content: str,
    mode: str,
    settings: Settings,
    simulate_challenge: bool = False,
    already_challenged: bool = False,
) -> LLMResult:
    """Return Reviewer's evaluation (approve_review or challenge) in Mock or Live Mode."""
    target = task.get("target_file") or ""
    if mode != "live":
        lower = goal_prompt.lower()
        wants_challenge = simulate_challenge or any(
            kw in lower for kw in ("challenge", "strict", "audit")
        )
        is_first_task = target.lower() != "readme.md"
        if wants_challenge and is_first_task and not already_challenged and not task.get("reviewer_note"):
            return LLMResult(
                data={
                    "thought": "Challenge first draft to require input validation and clearer structure.",
                    "message": (
                        f"Challenging `{target}`: please add input validation / edge-case checks "
                        "before marking this task Done."
                    ),
                    "action_type": "challenge",
                    "target": target,
                    "challenge_reason": "Needs explicit edge-case validation and clearer docstrings.",
                },
                api_calls=0,
                input_tokens=0,
                output_tokens=0,
            )

        return LLMResult(
            data={
                "thought": "File meets task requirements and follows workspace safety rules.",
                "message": f"Reviewed `{target}` for **{task.get('title')}** — looks good, moving to Done.",
                "action_type": "approve_review",
                "target": target,
                "challenge_reason": "",
            },
            api_calls=0,
            input_tokens=0,
            output_tokens=0,
        )

    user_prompt = (
        f"Goal: {goal_prompt}\n"
        f"Task: {task.get('title')} — {task.get('description')}\n"
        f"Target File: {target}\n"
        f"Previous Reviewer Note: {task.get('reviewer_note') or '(none)'}\n"
        f"File Contents:\n---\n{file_content[:4000]}\n---"
    )
    return call_gemini_json(REVIEWER_SYSTEM_PROMPT, user_prompt, settings)
