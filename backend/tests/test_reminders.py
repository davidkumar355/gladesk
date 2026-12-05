"""Unit tests for reminder generation, de-duplication, opt-in skipping, and Link channel."""

from datetime import date, timedelta
from urllib.parse import unquote

from sqlalchemy import select

from app.models import Member, Membership, Plan, ReminderLog, User
from app.services.channels.link import WhatsAppLinkChannel
from app.services.reminders import (
    build_message_context,
    generate_daily_reminders,
    get_or_create_settings,
)


def _create_member_with_offset(db, name: str, phone: str, end_date: date, opt_in=True, frozen=False, archived=False):
    plan = db.scalar(select(Plan).where(Plan.name == "Monthly"))
    owner = db.scalar(select(User).where(User.role == "OWNER"))
    member = Member(
        full_name=name,
        phone=phone,
        joined_on=end_date - timedelta(days=29),
        whatsapp_opt_in=opt_in,
        is_archived=archived,
    )
    db.add(member)
    db.flush()
    mship = Membership(
        member_id=member.id,
        plan_id=plan.id,
        plan_name=plan.name,
        duration_days=plan.duration_days,
        start_date=end_date - timedelta(days=29),
        end_date=end_date,
        amount_due=plan.price,
        status_override="FROZEN" if frozen else None,
        created_by=owner.id,
        event_type="NEW_JOIN",
    )
    db.add(mship)
    db.flush()
    return member, mship


def test_daily_reminder_generation_and_deduplication(db_session):
    today = date(2026, 12, 4)

    m_t5, _ = _create_member_with_offset(db_session, "T5 Member", "+919800000001", today + timedelta(days=5))
    m_t2, _ = _create_member_with_offset(db_session, "T2 Member", "+919800000002", today + timedelta(days=2))
    m_exp, _ = _create_member_with_offset(db_session, "Expiry Member", "+919800000003", today)
    m_ov3, _ = _create_member_with_offset(db_session, "Overdue Member", "+919800000004", today - timedelta(days=3))
    m_noopt, _ = _create_member_with_offset(
        db_session, "No OptIn", "+919800000005", today + timedelta(days=2), opt_in=False
    )
    _create_member_with_offset(db_session, "Frozen Member", "+919800000006", today + timedelta(days=2), frozen=True)
    _create_member_with_offset(db_session, "Archived Member", "+919800000007", today, archived=True)

    # Renewed member: old membership ended 3 days ago, newer membership ends in 25 days
    m_renewed, _ = _create_member_with_offset(
        db_session, "Already Renewed", "+919800000008", today - timedelta(days=3)
    )
    plan = db_session.scalar(select(Plan).where(Plan.name == "Monthly"))
    owner = db_session.scalar(select(User).where(User.role == "OWNER"))
    db_session.add(
        Membership(
            member_id=m_renewed.id,
            plan_id=plan.id,
            plan_name=plan.name,
            duration_days=30,
            start_date=today - timedelta(days=2),
            end_date=today + timedelta(days=27),
            amount_due=1000,
            created_by=owner.id,
            event_type="RENEWAL",
        )
    )
    db_session.commit()

    first = generate_daily_reminders(db_session, today=today)
    assert first["generated"] == 5
    assert first["pending"] == 4
    assert first["skipped"] == 1

    # Idempotency: running a second time generates 0 rows
    second = generate_daily_reminders(db_session, today=today)
    assert second["generated"] == 0

    rows = db_session.scalars(select(ReminderLog)).all()
    assert len(rows) == 5

    by_member = {r.member_id: r for r in rows}
    assert by_member[m_t5.id].reminder_type == "T_MINUS_5"
    assert by_member[m_t5.id].status == "PENDING"
    assert by_member[m_t2.id].reminder_type == "T_MINUS_2"
    assert by_member[m_exp.id].reminder_type == "EXPIRY_DAY"
    assert by_member[m_ov3.id].reminder_type == "OVERDUE_3"
    assert by_member[m_noopt.id].status == "SKIPPED"
    assert by_member[m_noopt.id].skip_reason == "no opt-in"
    assert m_renewed.id not in by_member


def test_whatsapp_link_channel_builds_encoded_wa_me_url(db_session):
    today = date(2026, 12, 4)
    member, mship = _create_member_with_offset(
        db_session, "Priya Verma", "+919123456789", today + timedelta(days=2)
    )
    setting = get_or_create_settings(db_session)
    db_session.commit()

    ctx = build_message_context(member, mship, "T_MINUS_2", setting, today=today)
    result = WhatsAppLinkChannel().send(member, None, ctx)

    assert result.success is True
    assert result.status == "PENDING"
    assert result.wa_url is not None
    assert result.wa_url.startswith("https://wa.me/919123456789?text=")
    decoded = unquote(result.wa_url.split("?text=", 1)[1])
    assert "Priya Verma" in decoded
    assert "Gladiator" in decoded or "GlaDesk" in decoded
    assert "06 Dec 2026" in decoded
