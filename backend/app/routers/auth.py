"""Authentication endpoints with rate-limited login."""

from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import (
    create_access_token,
    get_client_ip,
    get_current_user,
    login_rate_limiter,
    verify_password,
)
from app.database import get_db
from app.models import User
from app.schemas import LoginRequest, TokenResponse, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Authenticate a user and return a signed JWT access token."""
    username = payload.username.strip()
    client_ip = get_client_ip(request)
    rate_key = f"{client_ip}:{username.lower()}"
    login_rate_limiter.check_and_record(rate_key)

    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    login_rate_limiter.reset_key(rate_key)
    token = create_access_token(user)
    record_audit(db, user.id, "LOGIN", "user", user.id, {"ip": client_ip})
    db.commit()

    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: Annotated[User, Depends(get_current_user)]):
    """Return the currently authenticated user profile."""
    return current_user
