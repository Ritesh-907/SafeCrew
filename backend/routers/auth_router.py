"""Authentication routes: signup, login (with lockout), logout (server revocation), and user quota."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.auth import (
    check_login_rate_limit,
    clear_login_failures,
    create_user_session,
    get_client_ip,
    get_current_session_and_user,
    get_current_user,
    get_db_dependency,
    hash_password,
    record_failed_login,
    verify_password,
)
from backend.config import Settings, get_settings
from backend.core.orchestrator import get_or_create_daily_usage
from backend.models import User, UserSession
from backend.schemas import AuthResponse, LoginRequest, SignupRequest, UsageOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(
    body: SignupRequest,
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    existing_email = db.query(User).filter(User.email == body.email).first()
    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email already exists.",
        )

    existing_username = db.query(User).filter(User.username == body.username).first()
    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That username is already taken.",
        )

    user = User(
        email=body.email,
        username=body.username,
        password_hash=hash_password(body.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token, expires_at = create_user_session(db, user, settings)
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    request: Request,
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    client_ip = get_client_ip(request)
    check_login_rate_limit(db, body.email, client_ip, settings)

    user = db.query(User).filter(User.email == body.email).first()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        record_failed_login(db, body.email, client_ip, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    clear_login_failures(db, body.email, client_ip)
    token, expires_at = create_user_session(db, user, settings)
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserOut.model_validate(user),
    )


@router.post("/logout")
def logout(
    session_and_user: tuple[UserSession, User] = Depends(get_current_session_and_user),
    db: Session = Depends(get_db_dependency),
) -> dict[str, str]:
    db_session, _ = session_and_user
    db_session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"detail": "Logged out successfully."}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


@router.get("/usage", response_model=UsageOut)
def get_usage(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_dependency),
    settings: Settings = Depends(get_settings),
) -> UsageOut:
    usage = get_or_create_daily_usage(db, current_user.id)
    return UsageOut(
        usage_date=usage.usage_date,
        agent_steps=usage.agent_steps,
        daily_step_limit=settings.daily_step_limit_per_user,
        live_api_calls=usage.live_api_calls,
        daily_live_llm_limit=settings.daily_live_llm_limit_per_user,
        total_tokens=usage.total_tokens,
    )
