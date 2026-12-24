"""Shared pytest fixtures creating an isolated temporary database and FastAPI TestClient."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_safecrew.db"
    return Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        session_secret_key="pytest-secret-key-at-least-32-characters-long",
        session_ttl_hours=24,
        max_login_attempts=5,
        login_lockout_minutes=15,
        default_agent_mode="mock",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        max_steps_per_goal=10,
        daily_step_limit_per_user=50,
        daily_live_llm_limit_per_user=20,
        max_file_size_bytes=102400,
        max_files_per_project=50,
        max_project_storage_bytes=2097152,
        cors_origins=("http://localhost:8501",),
        app_env="test",
    )


@pytest.fixture()
def client(test_settings: Settings) -> TestClient:
    app = create_app(settings_override=test_settings)
    with TestClient(app) as tc:
        yield tc


def signup_user(client: TestClient, email: str, username: str, password: str = "Password123!") -> dict:
    resp = client.post(
        "/auth/signup",
        json={"email": email, "username": username, "password": password},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
