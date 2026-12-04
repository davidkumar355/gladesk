"""Owner-only Settings and Staff Account Management endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import hash_password, require_owner
from app.config import get_config, get_missing_whatsapp_env_vars
from app.database import get_db
from app.models import User
from app.schemas import (
    SettingsOut,
    SettingsUpdate,
    StaffCreateRequest,
    StaffUpdateRequest,
    TestMessageRequest,
    UserOut,
)
from app.services.channels.base import MessageContext
from app.services.channels.cloud_api import WhatsAppCloudApiChannel
from app.services.membership import normalize_indian_phone
from app.services.reminders import get_or_create_settings

router = APIRouter(prefix="/api", tags=["settings"])


def _serialize_settings(setting) -> SettingsOut:
    cfg = get_config()
    return SettingsOut(
        gym_name=setting.gym_name,
        gym_phone=setting.gym_phone,
        grace_period_days=setting.grace_period_days,
        reminder_days_before=setting.reminder_days_before,
        renewal_mode=setting.renewal_mode,
        messaging_channel=setting.messaging_channel,
        whatsapp_templates=setting.whatsapp_templates,
        api_template_names=setting.api_template_names,
        last_webhook_at=setting.last_webhook_at,
        missing_whatsapp_env_vars=get_missing_whatsapp_env_vars(cfg),
    )


@router.get("/settings", response_model=SettingsOut)
def get_settings(
    _: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Retrieve gym settings and WhatsApp API env readiness (OWNER only)."""
    setting = get_or_create_settings(db)
    db.commit()
    return _serialize_settings(setting)


@router.patch("/settings", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Update gym settings; refuses 'api' mode if required WHATSAPP_* env vars are missing."""
    setting = get_or_create_settings(db)
    changes = payload.model_dump(exclude_unset=True)

    if changes.get("messaging_channel") == "api":
        missing = get_missing_whatsapp_env_vars(get_config())
        if missing:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Cannot enable WhatsApp Cloud API mode: missing required environment variables.",
                    "missing_env_vars": missing,
                },
            )

    if "gym_phone" in changes and changes["gym_phone"] is not None:
        try:
            changes["gym_phone"] = normalize_indian_phone(changes["gym_phone"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    for field, value in changes.items():
        if field == "gym_name" and isinstance(value, str):
            value = value.strip()
        setattr(setting, field, value)

    record_audit(db, owner.id, "UPDATE_SETTINGS", "settings", 1, changes)
    db.commit()
    db.refresh(setting)
    return _serialize_settings(setting)


@router.post("/settings/test-message")
def send_test_whatsapp_message(
    payload: TestMessageRequest,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Send a test Meta WhatsApp Cloud API template message (OWNER only)."""
    missing = get_missing_whatsapp_env_vars(get_config())
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "WhatsApp Cloud API environment variables are missing.",
                "missing_env_vars": missing,
            },
        )

    try:
        normalized = normalize_indian_phone(payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    setting = get_or_create_settings(db)
    api_name = (setting.api_template_names or {}).get("T_MINUS_5", "gymdesk_expiry_5d")
    ctx = MessageContext(
        gym_name=setting.gym_name,
        member_name="Test Member",
        phone=normalized,
        plan_name="Monthly",
        expiry_date_str="31 Dec 2026",
        days_left=5,
        amount_due=1000,
        template_text="",
        api_template_name=api_name,
    )
    result = WhatsAppCloudApiChannel().send(None, None, ctx)
    record_audit(
        db,
        owner.id,
        "SEND_TEST_WHATSAPP",
        "settings",
        1,
        {"phone": normalized, "success": result.success, "error_code": result.error_code},
    )
    db.commit()

    return {
        "success": result.success,
        "provider_message_id": result.provider_message_id,
        "error_code": result.error_code,
        "error_message": result.error_message,
        "attempts": result.attempts,
    }


@router.get("/users", response_model=list[UserOut])
def list_users(
    _: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """List staff and owner accounts (OWNER only)."""
    return db.scalars(select(User).order_by(User.id.asc())).all()


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: StaffCreateRequest,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create a staff or owner account (OWNER only)."""
    username = payload.username.strip().lower()
    if db.scalar(select(User).where(User.username == username)) is not None:
        raise HTTPException(status_code=409, detail=f"Username '{username}' already exists.")

    user = User(
        name=payload.name.strip(),
        username=username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        owner.id,
        "CREATE_USER",
        "user",
        user.id,
        {"username": user.username, "role": user.role},
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: StaffUpdateRequest,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Update a staff account's name, password, role, or active state (OWNER only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")

    changes = payload.model_dump(exclude_unset=True)
    if "password" in changes and changes["password"] is not None:
        user.password_hash = hash_password(changes.pop("password"))
    if "name" in changes and changes["name"] is not None:
        user.name = changes.pop("name").strip()
    for field, val in changes.items():
        setattr(user, field, val)

    record_audit(
        db,
        owner.id,
        "UPDATE_USER",
        "user",
        user.id,
        {"updated_fields": list(payload.model_dump(exclude_unset=True).keys())},
    )
    db.commit()
    db.refresh(user)
    return user
