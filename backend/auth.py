"""Authentication, password hashing, expiring revocable sessions, rate limiting, and ownership guards."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import LoginAttempt, Project, User, UserSession

_password_hasher = PasswordHasher()
_bearer_scheme = HTTPBearer(auto_error=False)


def ensure_utc(dt: datetime) -> datetime:
    """Attach UTC tzinfo when SQLite returns a naive datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    """Hash a plain-text password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, ValueError):
        return False


def get_client_ip(request: Request) -> str:
    """Extract client IP safely (respecting single reverse-proxy X-Forwarded-For)."""
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


def check_login_rate_limit(
    db: Session,
    email_lower: str,
    client_ip: str,
    settings: Settings,
) -> None:
    """Block login attempts with HTTP 429 when account+IP is locked out."""
    now = datetime.now(timezone.utc)
    record = (
        db.query(LoginAttempt)
        .filter(LoginAttempt.email_lower == email_lower, LoginAttempt.client_ip == client_ip)
        .first()
    )
    if not record or not record.locked_until:
        return

    locked_until = ensure_utc(record.locked_until)
    if locked_until > now:
        remaining_sec = int((locked_until - now).total_seconds())
        remaining_min = max(1, (remaining_sec + 59) // 60)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Please wait {remaining_min} minute(s) and try again.",
        )


def record_failed_login(
    db: Session,
    email_lower: str,
    client_ip: str,
    settings: Settings,
) -> None:
    """Increment failed login counter and apply temporary lockout at threshold."""
    now = datetime.now(timezone.utc)
    window = timedelta(minutes=settings.login_lockout_minutes)
    record = (
        db.query(LoginAttempt)
        .filter(LoginAttempt.email_lower == email_lower, LoginAttempt.client_ip == client_ip)
        .first()
    )
    if not record:
        record = LoginAttempt(
            email_lower=email_lower,
            client_ip=client_ip,
            failed_count=1,
            first_failed_at=now,
            locked_until=None,
            updated_at=now,
        )
        db.add(record)
    else:
        first_failed = ensure_utc(record.first_failed_at)
        if now - first_failed > window:
            record.failed_count = 1
            record.first_failed_at = now
            record.locked_until = None
        else:
            record.failed_count += 1
        record.updated_at = now

    if record.failed_count >= settings.max_login_attempts:
        record.locked_until = now + window

    db.commit()


def clear_login_failures(db: Session, email_lower: str, client_ip: str) -> None:
    """Clear failed login tracking after a successful authentication."""
    record = (
        db.query(LoginAttempt)
        .filter(LoginAttempt.email_lower == email_lower, LoginAttempt.client_ip == client_ip)
        .first()
    )
    if record:
        db.delete(record)
        db.commit()


def create_user_session(db: Session, user: User, settings: Settings) -> tuple[str, datetime]:
    """Create a revocable DB session and return its signed JWT + expiry timestamp."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=settings.session_ttl_hours)
    session_id = uuid.uuid4().hex

    db_session = UserSession(
        id=session_id,
        user_id=user.id,
        expires_at=expires_at,
        revoked_at=None,
        created_at=now,
    )
    db.add(db_session)
    db.commit()

    payload = {
        "sub": str(user.id),
        "jti": session_id,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.session_secret_key, algorithm="HS256")
    return token, expires_at


def decode_token_or_401(token: str, settings: Settings) -> dict:
    """Verify JWT signature and expiry, raising HTTP 401 on any failure."""
    try:
        return jwt.decode(token, settings.session_secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Please log in again.",
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token. Please log in again.",
        ) from exc


def get_db_dependency():
    """Overridable DB dependency placeholder wired at app creation."""
    raise RuntimeError("Database dependency was not initialized.")


def get_current_session_and_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> tuple[UserSession, User]:
    """Authenticate Bearer JWT and confirm its server-side session is still active."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )

    payload = decode_token_or_401(credentials.credentials, settings)
    jti = payload.get("jti")
    sub = payload.get("sub")
    if not jti or not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session token.",
        )

    try:
        user_id = int(sub)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identity in token.",
        ) from exc

    db_session = (
        db.query(UserSession)
        .filter(UserSession.id == jti, UserSession.user_id == user_id)
        .first()
    )
    now = datetime.now(timezone.utc)
    if not db_session or db_session.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been logged out or revoked. Please log in again.",
        )
    if ensure_utc(db_session.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Please log in again.",
        )

    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or disabled.",
        )
    return db_session, user


def get_current_user(
    session_and_user: tuple[UserSession, User] = Depends(get_current_session_and_user),
) -> User:
    """Return the authenticated user for the current request."""
    return session_and_user[1]


def get_owned_project(db: Session, project_id: int, user_id: int) -> Project:
    """Verify the project exists AND belongs to the authenticated user."""
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.user_id == user_id)
        .first()
    )
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )
    return project
