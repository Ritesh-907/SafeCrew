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
    auto_run: bool = False

    @field_validator("prompt")
    @classmethod
    def clean_prompt(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Goal description must be at least 3 characters.")
        return cleaned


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
