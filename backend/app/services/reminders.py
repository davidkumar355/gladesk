"""Daily reminder generation, message rendering, and channel dispatch."""

from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    DEFAULT_API_TEMPLATE_NAMES,
    DEFAULT_WHATSAPP_TEMPLATES,
    Member,
    Membership,
    ReminderLog,
    Setting,
)
from app.services.channels.base import MessageChannel, MessageContext, SendResult
from app.services.channels.link import WhatsAppLinkChannel, build_wa_me_url, render_template_text
from app.services.membership import (
    STATUS_FROZEN,
    format_ist_date,
    parse_reminder_days,
    today_ist,
)

logger = logging.getLogger(__name__)


def get_or_create_settings(db: Session) -> Setting:
    """Return the single settings row, creating defaults if missing."""
    setting = db.get(Setting, 1)
    if setting is None:
        setting = Setting(
            id=1,
            gym_name="GlaDesk",
            gym_phone="+919876543210",
            grace_period_days=0,
            reminder_days_before="5,2",
            renewal_mode="EXTEND_FROM_EXPIRY",
            messaging_channel="link",
            whatsapp_templates=dict(DEFAULT_WHATSAPP_TEMPLATES),
            api_template_names=dict(DEFAULT_API_TEMPLATE_NAMES),
        )
        db.add(setting)
        db.flush()
    return setting


def determine_reminder_type(end_date: date, today: date, lead_days: list[int]) -> str | None:
    """Return the reminder_type triggered for end_date on today, or None."""
    delta = (end_date - today).days
    if delta == 0:
        return "EXPIRY_DAY"
    if delta == -3:
        return "OVERDUE_3"
    if delta > 0 and delta in lead_days:
        return f"T_MINUS_{delta}"
    return None


def build_message_context(
    member: Member,
    membership: Membership,
    reminder_type: str,
    setting: Setting,
    today: date | None = None,
) -> MessageContext:
    """Build MessageContext for rendering link or API template messages."""
    ref_today = today or today_ist()
    templates = setting.whatsapp_templates or DEFAULT_WHATSAPP_TEMPLATES
    api_names = setting.api_template_names or DEFAULT_API_TEMPLATE_NAMES

    template_text = (
        templates.get(reminder_type)
        or DEFAULT_WHATSAPP_TEMPLATES.get(reminder_type)
        or DEFAULT_WHATSAPP_TEMPLATES["T_MINUS_5"]
    )
    api_template_name = (
        api_names.get(reminder_type)
        or DEFAULT_API_TEMPLATE_NAMES.get(reminder_type)
        or DEFAULT_API_TEMPLATE_NAMES["T_MINUS_5"]
    )
    days_left = (membership.end_date - ref_today).days

    return MessageContext(
        gym_name=setting.gym_name,
        member_name=member.full_name,
        phone=member.phone or "",
        plan_name=membership.plan_name,
        expiry_date_str=format_ist_date(membership.end_date),
        days_left=days_left,
        amount_due=membership.amount_due,
        template_text=template_text,
        api_template_name=api_template_name,
    )


def render_reminder_preview(
    member: Member,
    membership: Membership,
    reminder_type: str,
    setting: Setting,
    today: date | None = None,
) -> tuple[str, str | None]:
    """Return (rendered_message_text, wa_me_url) for a member's reminder."""
    ctx = build_message_context(member, membership, reminder_type, setting, today)
    text = render_template_text(ctx.template_text, ctx)
    wa_url = build_wa_me_url(member.phone, text) if member.phone else None
    return text, wa_url


def resolve_channel_sender(messaging_channel: str) -> MessageChannel:
    """Resolve the configured MessageChannel implementation."""
    if messaging_channel == "api":
        from app.services.channels.cloud_api import WhatsAppCloudApiChannel

        return WhatsAppCloudApiChannel()
    return WhatsAppLinkChannel()


def apply_send_result(reminder: ReminderLog, result: SendResult) -> None:
    """Persist SendResult fields onto a ReminderLog row."""
    if result.attempts:
        reminder.attempts += result.attempts

    if result.success:
        reminder.status = result.status
        if result.provider_message_id:
            reminder.provider_message_id = result.provider_message_id
        if result.status == "SENT" and reminder.sent_at is None:
            reminder.sent_at = datetime.now(timezone.utc)
        reminder.error_code = None
        reminder.error_message = None
    else:
        reminder.status = "FAILED"
        reminder.error_code = result.error_code
        reminder.error_message = result.error_message


def generate_daily_reminders(
    db: Session,
    today: date | None = None,
    channel_override: MessageChannel | None = None,
) -> dict[str, Any]:
    """Generate today's reminders idempotently and dispatch in API mode if enabled."""
    ref_today = today or today_ist()
    setting = get_or_create_settings(db)
    lead_days = parse_reminder_days(setting.reminder_days_before)

    members = db.scalars(select(Member).where(Member.is_archived.is_(False))).all()
    sender = channel_override
    if sender is None and setting.messaging_channel == "api":
        sender = resolve_channel_sender("api")

    summary = {"generated": 0, "pending": 0, "sent": 0, "skipped": 0, "failed": 0}
    channel_code = "WHATSAPP_API" if setting.messaging_channel == "api" else "WHATSAPP_LINK"

    for member in members:
        latest = db.scalar(
            select(Membership)
            .where(Membership.member_id == member.id, Membership.is_voided.is_(False))
            .order_by(Membership.end_date.desc(), Membership.id.desc())
            .limit(1)
        )
        if latest is None or latest.status_override == STATUS_FROZEN:
            continue

        reminder_type = determine_reminder_type(latest.end_date, ref_today, lead_days)
        if reminder_type is None:
            continue

        existing = db.scalar(
            select(ReminderLog).where(
                ReminderLog.membership_id == latest.id,
                ReminderLog.reminder_type == reminder_type,
                ReminderLog.target_end_date == latest.end_date,
            )
        )
        if existing is not None:
            continue

        if not member.phone:
            row = ReminderLog(
                member_id=member.id,
                membership_id=latest.id,
                reminder_type=reminder_type,
                target_end_date=latest.end_date,
                channel=channel_code,
                status="SKIPPED",
                generated_on=ref_today,
                skip_reason="no phone number",
            )
            db.add(row)
            summary["generated"] += 1
            summary["skipped"] += 1
            continue

        if not member.whatsapp_opt_in:
            row = ReminderLog(
                member_id=member.id,
                membership_id=latest.id,
                reminder_type=reminder_type,
                target_end_date=latest.end_date,
                channel=channel_code,
                status="SKIPPED",
                generated_on=ref_today,
                skip_reason="no opt-in",
            )
            db.add(row)
            summary["generated"] += 1
            summary["skipped"] += 1
            continue

        row = ReminderLog(
            member_id=member.id,
            membership_id=latest.id,
            reminder_type=reminder_type,
            target_end_date=latest.end_date,
            channel=channel_code,
            status="PENDING",
            generated_on=ref_today,
        )
        db.add(row)
        db.flush()
        summary["generated"] += 1

        if sender is not None:
            ctx = build_message_context(member, latest, reminder_type, setting, ref_today)
            try:
                result = sender.send(member, row, ctx)
                apply_send_result(row, result)
            except Exception as exc:  # pragma: no cover - defensive guard
                logger.exception("Unexpected error dispatching reminder %s", row.id)
                row.status = "FAILED"
                row.error_code = "INTERNAL_ERROR"
                row.error_message = str(exc)

            if row.status == "SENT":
                summary["sent"] += 1
            elif row.status == "FAILED":
                summary["failed"] += 1
            else:
                summary["pending"] += 1
        else:
            summary["pending"] += 1

    db.commit()
    return summary
