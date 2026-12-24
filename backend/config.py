"""Server configuration loaded strictly from environment variables (.env locally)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def normalize_database_url(raw_url: str) -> str:
    """Ensure postgres:// or postgresql:// URLs use the psycopg v3 SQLAlchemy driver."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_secret_key: str
    session_ttl_hours: int
    max_login_attempts: int
    login_lockout_minutes: int
    default_agent_mode: str
    gemini_api_key: str
    gemini_model: str
    max_steps_per_goal: int
    daily_step_limit_per_user: int
    daily_live_llm_limit_per_user: int
    max_file_size_bytes: int
    max_files_per_project: int
    max_project_storage_bytes: int
    cors_origins: tuple[str, ...]
    app_env: str


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings from process environment once and validate production secrets."""
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    raw_db = os.getenv("DATABASE_URL", "sqlite:///./data/safecrew_dev.db")
    db_url = normalize_database_url(raw_db)

    secret = os.getenv("SESSION_SECRET_KEY", "").strip()
    if not secret:
        if app_env == "production":
            raise RuntimeError("SESSION_SECRET_KEY must be set in production.")
        # Safe local/test fallback; production must provide a strong random key.
        secret = "dev-only-insecure-secret-change-in-env-32bytes"

    cors_raw = os.getenv("BACKEND_CORS_ORIGINS", "http://localhost:8501")
    cors_origins = tuple(o.strip() for o in cors_raw.split(",") if o.strip())

    mode = os.getenv("DEFAULT_AGENT_MODE", "mock").strip().lower()
    if mode not in {"mock", "live"}:
        mode = "mock"

    return Settings(
        database_url=db_url,
        session_secret_key=secret,
        session_ttl_hours=max(1, _int_env("SESSION_TTL_HOURS", 24)),
        max_login_attempts=max(1, _int_env("MAX_LOGIN_ATTEMPTS", 5)),
        login_lockout_minutes=max(1, _int_env("LOGIN_LOCKOUT_MINUTES", 15)),
        default_agent_mode=mode,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip() or "gemini-flash-latest",
        max_steps_per_goal=max(1, _int_env("MAX_STEPS_PER_GOAL", 10)),
        daily_step_limit_per_user=max(1, _int_env("DAILY_STEP_LIMIT_PER_USER", 50)),
        daily_live_llm_limit_per_user=max(1, _int_env("DAILY_LIVE_LLM_LIMIT_PER_USER", 20)),
        max_file_size_bytes=max(1024, _int_env("MAX_FILE_SIZE_BYTES", 102400)),
        max_files_per_project=max(1, _int_env("MAX_FILES_PER_PROJECT", 50)),
        max_project_storage_bytes=max(1024, _int_env("MAX_PROJECT_STORAGE_BYTES", 2097152)),
        cors_origins=cors_origins,
        app_env=app_env,
    )
