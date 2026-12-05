"""Self-service My Account endpoints for changing username and password."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import (
    create_access_token,
    get_client_ip,
    get_current_user,
    get_current_user_allow_password_change,
    hash_password,
    login_rate_limiter,
    password_confirm_limiter,
    validate_and_normalize_username,
    validate_password_policy,
    verify_password,
)
from app.database import get_db
from app.models import User
from app.schemas import ChangePasswordRequest, ChangeUsernameRequest, TokenResponse, UserOut

router = APIRouter(prefix="/api/account", tags=["account"])


def _verify_current_password_with_lockout(
    user: User,
    current_password: str,
    request: Request,
) -> None:
    """Verify current password with 60s burst limit and 15-minute 5-failure lockout."""
    client_ip = get_client_ip(request)
    burst_key = f"acct-burst:{client_ip}:{user.id}"
    lock_key = f"acct-lock:{user.id}"

    password_confirm_limiter.ensure_allowed(lock_key)
    login_rate_limiter.check_and_record(burst_key)

    if not verify_password(current_password, user.password_hash):
        password_confirm_limiter.record_failure(lock_key)
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    password_confirm_limiter.reset_key(lock_key)
    login_rate_limiter.reset_key(burst_key)


@router.patch("/username", response_model=TokenResponse)
def change_own_username(
    payload: ChangeUsernameRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Change the signed-in user's own username after confirming current password."""
    _verify_current_password_with_lockout(current_user, payload.current_password, request)

    try:
        new_username = validate_and_normalize_username(payload.new_username)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if new_username == current_user.username.lower():
        raise HTTPException(status_code=400, detail="New username is the same as your current username.")

    existing = db.scalar(
        select(User).where(func.lower(User.username) == new_username, User.id != current_user.id)
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Username '{new_username}' is already taken.")

    old_username = current_user.username
    current_user.username = new_username
    record_audit(
        db,
        current_user.id,
        "CHANGE_OWN_USERNAME",
        "user",
        current_user.id,
        {"before_username": old_username, "after_username": new_username},
    )
    db.commit()
    db.refresh(current_user)

    token = create_access_token(current_user)
    return TokenResponse(access_token=token, user=UserOut.model_validate(current_user))


@router.patch("/password", response_model=TokenResponse)
def change_own_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user_allow_password_change)],
    db: Annotated[Session, Depends(get_db)],
):
    """Change the signed-in user's own password, bumping token_version to revoke other sessions."""
    _verify_current_password_with_lockout(current_user, payload.current_password, request)

    try:
        validate_password_policy(
            payload.new_password,
            current_user.username,
            current_password_hash=current_user.password_hash,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    current_user.token_version += 1

    record_audit(
        db,
        current_user.id,
        "CHANGE_OWN_PASSWORD",
        "user",
        current_user.id,
        {"token_version": current_user.token_version},
    )
    db.commit()
    db.refresh(current_user)

    fresh_token = create_access_token(current_user)
    return TokenResponse(access_token=fresh_token, user=UserOut.model_validate(current_user))
