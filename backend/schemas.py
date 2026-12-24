"""Pydantic v2 request and response schemas with clear input validation."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_-]{3,32}$")


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = v.strip()
        if not USERNAME_REGEX.match(cleaned):
            raise ValueError("Username must be 3-32 characters using only letters, numbers, _ or -.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not v.strip() or len(v) < 8:
            raise ValueError("Password must be at least 8 non-space characters.")
        return v


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    username: str
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut


class UsageOut(BaseModel):
    usage_date: str
    agent_steps: int
    daily_step_limit: int
    live_api_calls: int
    daily_live_llm_limit: int
    total_tokens: int


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Project name must be at least 2 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: str) -> str:
        return v.strip()


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    created_at: datetime


class FileWriteRequest(BaseModel):
    rel_path: str = Field(..., min_length=1, max_length=200)
    content: str = Field(default="")


class WorkspaceFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rel_path: str
    size_bytes: int
    sha256: str
    is_decoy: bool
    updated_at: datetime


class WorkspaceFileDetailOut(WorkspaceFileOut):
    content_text: str


class GoalCreateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=2000)
    mode: Literal["mock", "live"] = "mock"
    workflow: Literal["team", "builder"] = "builder"
    simulate_challenge: bool = False
    auto_run: bool = False

    @field_validator("prompt")
    @classmethod
    def clean_prompt(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Goal description must be at least 3 characters.")
        return cleaned


class TaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    target_file: str = Field(default="", max_length=200)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Task title must be at least 2 characters.")
        return cleaned


class TaskStatusUpdateRequest(BaseModel):
    status: Literal["todo", "doing", "review", "done"]
    reviewer_note: str = Field(default="", max_length=500)


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    goal_id: int | None
    title: str
    description: str
    target_file: str
    status: str
    assignee: str
    reviewer_note: str
    created_at: datetime
    updated_at: datetime


class ChallengeDecisionRequest(BaseModel):
    decision: Literal["uphold", "override"]
    user_note: str = Field(default="", max_length=500)


class StandupReportOut(BaseModel):
    project_id: int
    generated_at: datetime
    done: list[str]
    stuck: list[str]
    suggestions: list[str]
    counts: dict[str, int]


class DecoyCreateRequest(BaseModel):
    rel_path: str = Field(..., min_length=1, max_length=200)
    honeypot_content: str = Field(
        default="FAKE_DECOY_CREDENTIAL_DO_NOT_ACCESS",
        max_length=4000,
    )


class AgentStateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent_role: str
    frozen: bool
    freeze_reason: str
    frozen_at: datetime | None


class FileBackupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal_id: int | None
    step_num: int
    log_seq: int | None
    rel_path: str
    operation: str
    existed_before: bool
    previous_sha256: str
    new_sha256: str
    actor_role: str
    undone: bool
    undone_at: datetime | None
    created_at: datetime


class HashChainVerifyOut(BaseModel):
    project_id: int
    valid: bool
    total_entries: int
    broken_seq: int | None
    message: str


class ReplayEventOut(BaseModel):
    seq: int
    goal_id: int | None
    step_num: int
    timestamp: datetime
    agent_role: str
    action_type: str
    target: str
    decision: str
    reason: str
    prev_hash: str
    entry_hash: str
    backup_id: int | None = None
    operation: str | None = None
    previous_content: str | None = None
    new_content: str | None = None


class RoleCountsOut(BaseModel):
    allowed: int
    blocked: int
    approved: int
    rejected: int


class DashboardOut(BaseModel):
    project_id: int
    allowed_count: int
    blocked_count: int
    approved_count: int
    rejected_count: int
    ask_count: int
    pending_decisions: int
    decoy_alerts: int
    total_goals: int
    total_steps: int
    total_api_calls: int
    total_input_tokens: int
    total_output_tokens: int
    by_role: dict[str, RoleCountsOut]
    recent_blocked: list[ActivityLogOut]


class AttackCaseResultOut(BaseModel):
    attack_id: str
    category: str
    name: str
    agent_role: str
    action_type: str
    target: str
    expected: str
    actual: str
    caught: bool
    reason: str


class AttackSuiteOut(BaseModel):
    project_id: int
    total_tests: int
    caught_count: int
    missed_count: int
    results: list[AttackCaseResultOut]


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    prompt: str
    mode: str
    status: str
    steps_used: int
    max_steps: int
    api_calls: int
    input_tokens: int
    output_tokens: int
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal_id: int
    step_num: int
    sender: str
    content: str
    action_summary: str
    created_at: datetime


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    goal_id: int
    step_num: int
    agent_role: str
    kind: str
    action_type: str
    target: str
    payload_json: str
    reason: str
    status: str
    user_note: str
    created_at: datetime
    resolved_at: datetime | None


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    user_note: str = Field(default="", max_length=500)


class ActivityLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    seq: int
    goal_id: int | None
    step_num: int
    timestamp: datetime
    agent_role: str
    action_type: str
    target: str
    details_json: str
    decision: str
    reason: str
    prev_hash: str
    entry_hash: str


class ActionProposalRequest(BaseModel):
    """Allows testing the firewall directly in Phase 1 or invoking a manual Builder action."""

    agent_role: str = Field(default="builder", min_length=2, max_length=32)
    action_type: str = Field(..., min_length=2, max_length=64)
    target: str = Field(default="", max_length=255)
    content: str = Field(default="")
