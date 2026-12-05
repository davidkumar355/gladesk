"""Shared ORM-to-schema serialization helpers."""

from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Member, Membership, User
from app.schemas import MemberSummary, MembershipOut
from app.services.membership import compute_membership_status


def get_latest_membership(db: Session, member_id: int) -> Membership | None:
    """Return the member's current non-voided membership (latest end_date, tie-break by id desc)."""
    return db.scalar(
        select(Membership)
        .where(Membership.member_id == member_id, Membership.is_voided.is_(False))
        .order_by(Membership.end_date.desc(), Membership.id.desc())
        .limit(1)
    )


def serialize_membership(
    membership: Membership,
    today: date,
    grace_period_days: int,
    window_days: int,
    creator_name: str | None = None,
) -> MembershipOut:
    """Serialize a Membership ORM row with computed IST status and days_delta."""
    status = compute_membership_status(
        end_date=membership.end_date,
        status_override=membership.status_override,
        today=today,
        grace_period_days=grace_period_days,
        reminder_window_days=window_days,
    )
    days_delta = (membership.end_date - today).days
    resolved_creator_name = creator_name
    if resolved_creator_name is None and membership.creator is not None:
        resolved_creator_name = membership.creator.name
    return MembershipOut(
        id=membership.id,
        member_id=membership.member_id,
        plan_id=membership.plan_id,
        plan_name=membership.plan_name,
        duration_days=membership.duration_days,
        start_date=membership.start_date,
        end_date=membership.end_date,
        amount_due=membership.amount_due,
        status_override=membership.status_override,
        computed_status=status,
        days_delta=days_delta,
        created_at=membership.created_at,
        created_by=membership.created_by,
        created_by_name=resolved_creator_name,
        event_type=membership.event_type,
        edited_at=membership.edited_at,
        edited_by=membership.edited_by,
        note=membership.note,
        is_voided=membership.is_voided,
    )


def build_member_summary(
    member: Member,
    latest: Membership | None,
    today: date,
    grace_period_days: int,
    window_days: int,
) -> MemberSummary:
    """Serialize MemberSummary with optional current membership."""
    current = (
        serialize_membership(latest, today, grace_period_days, window_days)
        if latest is not None
        else None
    )
    return MemberSummary(
        id=member.id,
        user_code=member.user_code,
        full_name=member.full_name,
        phone=member.phone,
        photo_path=member.photo_path,
        whatsapp_opt_in=member.whatsapp_opt_in,
        is_archived=member.is_archived,
        current_membership=current,
    )
