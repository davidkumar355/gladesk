"""WhatsApp reminders queue, daily job trigger, mark-sent, skip, and direct link endpoints."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import get_current_user, require_owner
from app.database import get_db
from app.models import Member, Membership, ReminderLog, User
from app.presenters import get_latest_membership
from app.schemas import (
    DirectLinkOut,
    DirectLinkRequest,
    ReminderCounts,
    ReminderOut,
    RemindersListOut,
    SkipReminderRequest,
)
from app.services.membership import today_ist
from app.services.reminders import (
    apply_send_result,
    build_message_context,
    generate_daily_reminders,
    get_or_create_settings,
    render_reminder_preview,
    resolve_channel_sender,
)

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


def _serialize_reminder(reminder: ReminderLog, setting, today, hide_raw_error: bool) -> ReminderOut:
    member = reminder.member
    membership = reminder.membership
    message_text, wa_url = render_reminder_preview(
        member=member,
        membership=membership,
        reminder_type=reminder.reminder_type,
        setting=setting,
        today=today,
    )
    return ReminderOut(
        id=reminder.id,
        member_id=member.id,
        member_name=member.full_name,
        member_user_code=member.user_code,
        member_phone=member.phone,
        membership_id=membership.id,
        plan_name=membership.plan_name,
        expiry_date=membership.end_date,
        days_delta=(membership.end_date - today).days,
        reminder_type=reminder.reminder_type,
        channel=reminder.channel,
        status=reminder.status,
        provider_message_id=reminder.provider_message_id,
        attempts=reminder.attempts,
        error_code=None if hide_raw_error else reminder.error_code,
        error_message=(
            "Message delivery failed. Ask the owner to check settings or send via link."
            if (hide_raw_error and reminder.error_message)
            else reminder.error_message
        ),
        generated_on=reminder.generated_on,
        sent_at=reminder.sent_at,
        delivered_at=reminder.delivered_at,
        skip_reason=reminder.skip_reason,
        message_preview=message_text,
        wa_url=wa_url,
    )


@router.get("", response_model=RemindersListOut)
def list_reminders(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    tab: str = Query(default="PENDING"),
):
    """List reminders for the selected status tab along with tab counts."""
    setting = get_or_create_settings(db)
    today = today_ist()
    tab_upper = tab.strip().upper()

    rows_counts = db.execute(
        select(ReminderLog.status, func.count(ReminderLog.id)).group_by(ReminderLog.status)
    ).all()
    counts_map = {status_key: count for status_key, count in rows_counts}

    if tab_upper == "SENT":
        target_statuses = ["SENT", "DELIVERED", "READ"]
    elif tab_upper in ("PENDING", "FAILED", "SKIPPED"):
        target_statuses = [tab_upper]
    else:
        target_statuses = ["PENDING", "SENT", "DELIVERED", "READ", "FAILED", "SKIPPED"]

    reminders = db.scalars(
        select(ReminderLog)
        .where(ReminderLog.status.in_(target_statuses))
        .order_by(ReminderLog.generated_on.desc(), ReminderLog.id.asc())
    ).all()

    hide_raw_error = current_user.role != "OWNER"
    items = [_serialize_reminder(r, setting, today, hide_raw_error) for r in reminders]

    counts = ReminderCounts(
        pending=counts_map.get("PENDING", 0),
        sent=counts_map.get("SENT", 0) + counts_map.get("DELIVERED", 0) + counts_map.get("READ", 0),
        failed=counts_map.get("FAILED", 0),
        skipped=counts_map.get("SKIPPED", 0),
    )

    return RemindersListOut(
        messaging_channel=setting.messaging_channel,
        counts=counts,
        items=items,
    )


@router.post("/run-daily")
def trigger_daily_reminders(
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Manually execute the daily reminder generation job (OWNER only)."""
    summary = generate_daily_reminders(db)
    record_audit(db, owner.id, "RUN_DAILY_REMINDERS", "reminders", None, summary)
    db.commit()
    return summary


@router.post("/{reminder_id}/mark-sent", response_model=ReminderOut)
def mark_reminder_sent(
    reminder_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Mark a link-mode reminder as SENT after staff clicks Send on WhatsApp."""
    reminder = db.get(ReminderLog, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")

    reminder.status = "SENT"
    reminder.sent_at = datetime.now(timezone.utc)
    reminder.sent_by = current_user.id
    reminder.error_code = None
    reminder.error_message = None

    record_audit(
        db,
        current_user.id,
        "MARK_REMINDER_SENT",
        "reminder",
        reminder.id,
        {"member_id": reminder.member_id, "channel": reminder.channel},
    )
    db.commit()
    db.refresh(reminder)

    setting = get_or_create_settings(db)
    return _serialize_reminder(reminder, setting, today_ist(), current_user.role != "OWNER")


@router.post("/{reminder_id}/skip", response_model=ReminderOut)
def skip_reminder(
    reminder_id: int,
    payload: SkipReminderRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Mark a reminder as SKIPPED with a staff-provided reason."""
    reminder = db.get(ReminderLog, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")

    reminder.status = "SKIPPED"
    reminder.skip_reason = payload.reason.strip()
    reminder.sent_by = current_user.id

    record_audit(
        db,
        current_user.id,
        "SKIP_REMINDER",
        "reminder",
        reminder.id,
        {"member_id": reminder.member_id, "reason": reminder.skip_reason},
    )
    db.commit()
    db.refresh(reminder)

    setting = get_or_create_settings(db)
    return _serialize_reminder(reminder, setting, today_ist(), current_user.role != "OWNER")


@router.post("/{reminder_id}/retry", response_model=ReminderOut)
def retry_api_reminder(
    reminder_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Retry sending a FAILED WhatsApp API reminder."""
    reminder = db.get(ReminderLog, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    if reminder.status not in ("FAILED", "PENDING"):
        raise HTTPException(status_code=400, detail="Only FAILED or PENDING reminders can be retried.")

    setting = get_or_create_settings(db)
    today = today_ist()
    ctx = build_message_context(reminder.member, reminder.membership, reminder.reminder_type, setting, today)
    sender = resolve_channel_sender("api")
    result = sender.send(reminder.member, reminder, ctx)
    apply_send_result(reminder, result)
    if result.success:
        reminder.channel = "WHATSAPP_API"
        reminder.sent_by = current_user.id

    record_audit(
        db,
        current_user.id,
        "RETRY_REMINDER",
        "reminder",
        reminder.id,
        {"status": reminder.status, "attempts": reminder.attempts, "error_code": reminder.error_code},
    )
    db.commit()
    db.refresh(reminder)
    return _serialize_reminder(reminder, setting, today, current_user.role != "OWNER")


@router.post("/{reminder_id}/fallback-link", response_model=ReminderOut)
def fallback_reminder_to_link(
    reminder_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Fall back from failed API reminder to wa.me link mode and mark SENT."""
    reminder = db.get(ReminderLog, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")

    reminder.channel = "WHATSAPP_LINK"
    reminder.status = "SENT"
    reminder.sent_at = datetime.now(timezone.utc)
    reminder.sent_by = current_user.id
    reminder.error_code = None
    reminder.error_message = None

    record_audit(
        db,
        current_user.id,
        "FALLBACK_REMINDER_LINK",
        "reminder",
        reminder.id,
        {"member_id": reminder.member_id, "channel": "WHATSAPP_LINK"},
    )
    db.commit()
    db.refresh(reminder)

    setting = get_or_create_settings(db)
    return _serialize_reminder(reminder, setting, today_ist(), current_user.role != "OWNER")


@router.post("/direct-link", response_model=DirectLinkOut)
def build_direct_whatsapp_link(
    payload: DirectLinkRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Build an ad-hoc wa.me reminder link for a member from Dashboard or Member Detail."""
    member = db.get(Member, payload.member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found.")
    if not member.phone:
        raise HTTPException(status_code=400, detail="Member has no phone number.")
    latest: Membership | None = get_latest_membership(db, member.id)
    if latest is None:
        raise HTTPException(status_code=400, detail="Member has no membership.")

    setting = get_or_create_settings(db)
    today = today_ist()
    delta = (latest.end_date - today).days

    if payload.reminder_type:
        rtype = payload.reminder_type
    elif delta < 0:
        rtype = "OVERDUE_3"
    elif delta == 0:
        rtype = "EXPIRY_DAY"
    elif delta <= 2:
        rtype = "T_MINUS_2"
    else:
        rtype = "T_MINUS_5"

    message_text, wa_url = render_reminder_preview(member, latest, rtype, setting, today)
    record_audit(
        db,
        current_user.id,
        "DIRECT_WHATSAPP_LINK",
        "member",
        member.id,
        {"reminder_type": rtype},
    )
    db.commit()
    return DirectLinkOut(wa_url=wa_url, message_text=message_text)
