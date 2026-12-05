"""Dashboard and owner-only financial/retention/by-staff reports endpoints."""

from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_owner
from app.database import get_db
from app.models import Member, Membership, Payment, ReminderLog, User
from app.presenters import get_latest_membership
from app.schemas import (
    DashboardOut,
    DashboardRow,
    FailedReminderBannerItem,
    MonthlyRevenuePoint,
    ReportsByStaffRow,
    ReportsOut,
)
from app.services.history import get_linked_payment
from app.services.membership import (
    STATUS_ACTIVE,
    STATUS_EXPIRED,
    STATUS_EXPIRING_SOON,
    compute_membership_status,
    get_reminder_window_days,
    to_ist_date,
    today_ist,
)
from app.services.reminders import get_or_create_settings

router = APIRouter(prefix="/api", tags=["reports"])


def _shift_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta_months
    return total // 12, (total % 12) + 1


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Return home dashboard KPIs, action-required buckets, and 24h failed API banner."""
    setting = get_or_create_settings(db)
    today = today_ist()
    window = get_reminder_window_days(setting.reminder_days_before)
    grace = setting.grace_period_days

    members = db.scalars(select(Member).where(Member.is_archived.is_(False))).all()

    active_count = 0
    expiring_5d_count = 0
    expired_count = 0
    expiring_2d: list[DashboardRow] = []
    expiring_5d: list[DashboardRow] = []
    expired_pending: list[DashboardRow] = []

    for member in members:
        latest = get_latest_membership(db, member.id)
        if latest is None:
            continue
        status = compute_membership_status(
            end_date=latest.end_date,
            status_override=latest.status_override,
            today=today,
            grace_period_days=grace,
            reminder_window_days=window,
        )
        delta = (latest.end_date - today).days
        row = DashboardRow(
            member_id=member.id,
            user_code=member.user_code,
            full_name=member.full_name,
            phone=member.phone,
            plan_name=latest.plan_name,
            end_date=latest.end_date,
            days_delta=delta,
            status=status,
        )
        if status == STATUS_ACTIVE:
            active_count += 1
        elif status == STATUS_EXPIRING_SOON:
            expiring_5d_count += 1
            if delta <= 2:
                expiring_2d.append(row)
            else:
                expiring_5d.append(row)
        elif status == STATUS_EXPIRED:
            expired_count += 1
            expired_pending.append(row)

    expiring_2d.sort(key=lambda r: (r.end_date, r.full_name.lower()))
    expiring_5d.sort(key=lambda r: (r.end_date, r.full_name.lower()))
    expired_pending.sort(key=lambda r: (r.end_date, r.full_name.lower()), reverse=True)

    # Revenue collected today and this month in IST (excluding voided payments)
    all_payments = db.scalars(select(Payment).where(Payment.is_voided.is_(False))).all()
    collected_today = 0
    collected_month = 0
    for payment in all_payments:
        p_date = to_ist_date(payment.paid_on)
        if p_date == today:
            collected_today += payment.amount_paid
        if p_date.year == today.year and p_date.month == today.month:
            collected_month += payment.amount_paid

    pending_reminders_count = (
        db.scalar(select(func.count(ReminderLog.id)).where(ReminderLog.status == "PENDING")) or 0
    )

    failed_24h_errors: list[FailedReminderBannerItem] = []
    if setting.messaging_channel == "api":
        cutoff_utc = datetime.now(timezone.utc) - timedelta(hours=24)
        failed_rows = db.scalars(
            select(ReminderLog)
            .where(ReminderLog.status == "FAILED", ReminderLog.generated_on >= today - timedelta(days=1))
            .order_by(ReminderLog.id.desc())
        ).all()
        for r in failed_rows:
            if r.sent_at is not None:
                sent_dt = r.sent_at if r.sent_at.tzinfo else r.sent_at.replace(tzinfo=timezone.utc)
                if sent_dt < cutoff_utc:
                    continue
            failed_24h_errors.append(
                FailedReminderBannerItem(
                    reminder_id=r.id,
                    member_name=r.member.full_name,
                    error_code=r.error_code if current_user.role == "OWNER" else None,
                    error_message=r.error_message if current_user.role == "OWNER" else None,
                )
            )

    return DashboardOut(
        active_count=active_count,
        expiring_5d_count=expiring_5d_count,
        expired_count=expired_count,
        collected_today=collected_today,
        collected_month=collected_month,
        pending_reminders_count=pending_reminders_count,
        messaging_channel=setting.messaging_channel,
        failed_24h_count=len(failed_24h_errors),
        failed_24h_errors=failed_24h_errors,
        expiring_2d=expiring_2d,
        expiring_5d=expiring_5d,
        expired_pending=expired_pending,
    )


@router.get("/reports", response_model=ReportsOut)
def get_reports(
    _: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
    start_date: date | None = None,
    end_date: date | None = None,
):
    """Return monthly collection, joins/renewals/lapses, retention, 6-month trend, and By Staff (OWNER only)."""
    setting = get_or_create_settings(db)
    today = today_ist()
    grace = setting.grace_period_days
    window = get_reminder_window_days(setting.reminder_days_before)

    s_date = start_date or date(today.year, today.month, 1)
    e_date = end_date or date(today.year, today.month, monthrange(today.year, today.month)[1])

    # 1. Collections this month + 6-month series (excluding voided payments)
    month_keys: list[tuple[int, int]] = [_shift_month(today.year, today.month, i) for i in range(-5, 1)]
    month_totals: dict[tuple[int, int], int] = {k: 0 for k in month_keys}
    by_method: dict[str, int] = {"UPI": 0, "CASH": 0, "CARD": 0, "OTHER": 0}
    total_collected = 0

    payments = db.scalars(select(Payment).where(Payment.is_voided.is_(False))).all()
    for p in payments:
        p_date = to_ist_date(p.paid_on)
        key = (p_date.year, p_date.month)
        if key in month_totals:
            month_totals[key] += p.amount_paid
        if key == (today.year, today.month):
            total_collected += p.amount_paid
            by_method[p.method] = by_method.get(p.method, 0) + p.amount_paid

    monthly_revenue = [
        MonthlyRevenuePoint(
            month=f"{y:04d}-{m:02d}",
            label=date(y, m, 1).strftime("%b %Y"),
            total=month_totals[(y, m)],
        )
        for y, m in month_keys
    ]

    # 2. Joins, renewals, lapses, retention (excluding voided memberships)
    members = db.scalars(select(Member).where(Member.is_archived.is_(False))).all()
    new_joins = 0
    renewals = 0
    lapses = 0

    prev_y, prev_m = _shift_month(today.year, today.month, -1)
    last_month_expired_total = 0
    last_month_renewed_count = 0

    for member in members:
        if member.joined_on.year == today.year and member.joined_on.month == today.month:
            new_joins += 1

        mships = db.scalars(
            select(Membership)
            .where(Membership.member_id == member.id, Membership.is_voided.is_(False))
            .order_by(Membership.start_date.asc(), Membership.id.asc())
        ).all()
        if not mships:
            continue

        for ms in mships:
            if (
                ms.event_type == "RENEWAL"
                and to_ist_date(ms.created_at).year == today.year
                and to_ist_date(ms.created_at).month == today.month
            ):
                renewals += 1

        latest = mships[-1]
        latest_status = compute_membership_status(
            latest.end_date, latest.status_override, today, grace, window
        )
        if (
            latest.end_date.year == today.year
            and latest.end_date.month == today.month
            and latest_status == STATUS_EXPIRED
        ):
            lapses += 1

        for idx, ms in enumerate(mships):
            if ms.end_date.year == prev_y and ms.end_date.month == prev_m:
                last_month_expired_total += 1
                if idx < len(mships) - 1:
                    last_month_renewed_count += 1
                break

    retention_percent = (
        round((last_month_renewed_count / last_month_expired_total) * 100.0, 1)
        if last_month_expired_total > 0
        else 100.0
    )

    api_sent_this_month: int | None = None
    api_delivery_rate: float | None = None
    if setting.messaging_channel == "api":
        first_of_month = date(today.year, today.month, 1)
        api_rows = db.scalars(
            select(ReminderLog).where(
                ReminderLog.channel == "WHATSAPP_API",
                ReminderLog.generated_on >= first_of_month,
            )
        ).all()
        sent_or_more = [r for r in api_rows if r.status in ("SENT", "DELIVERED", "READ")]
        delivered_or_read = [r for r in api_rows if r.status in ("DELIVERED", "READ")]
        api_sent_this_month = len(sent_or_more)
        api_delivery_rate = (
            round((len(delivered_or_read) / len(sent_or_more)) * 100.0, 1)
            if sent_or_more
            else 0.0
        )

    # 3. By Staff table built from the same non-voided History entries for [s_date, e_date]
    users_map = {u.id: u for u in db.scalars(select(User)).all()}
    staff_stats: dict[int, dict] = defaultdict(
        lambda: {
            "events": 0,
            "new_members": 0,
            "renewals": 0,
            "total_collected": 0,
            "by_method": {"UPI": 0, "CASH": 0, "CARD": 0, "OTHER": 0},
        }
    )

    all_non_voided = db.scalars(
        select(Membership).where(Membership.is_voided.is_(False))
    ).all()
    for ms in all_non_voided:
        c_date = to_ist_date(ms.created_at)
        if c_date < s_date or c_date > e_date:
            continue
        pay = get_linked_payment(db, ms.id)
        amt = pay.amount_paid if (pay and not pay.is_voided) else ms.amount_due
        method = pay.method if pay else "CASH"

        bucket = staff_stats[ms.created_by]
        bucket["events"] += 1
        if ms.event_type == "NEW_JOIN":
            bucket["new_members"] += 1
        else:
            bucket["renewals"] += 1
        bucket["total_collected"] += amt
        bucket["by_method"][method] = bucket["by_method"].get(method, 0) + amt

    by_staff = [
        ReportsByStaffRow(
            user_id=uid,
            name=users_map[uid].name if uid in users_map else f"User #{uid}",
            is_active=users_map[uid].is_active if uid in users_map else False,
            events=st["events"],
            new_members=st["new_members"],
            renewals=st["renewals"],
            total_collected=st["total_collected"],
            by_method=st["by_method"],
        )
        for uid, st in sorted(
            staff_stats.items(), key=lambda kv: kv[1]["total_collected"], reverse=True
        )
    ]

    return ReportsOut(
        month_label=today.strftime("%b %Y"),
        start_date=s_date,
        end_date=e_date,
        total_collected=total_collected,
        by_method=by_method,
        new_joins=new_joins,
        renewals=renewals,
        lapses=lapses,
        retention_percent=retention_percent,
        last_month_expired_total=last_month_expired_total,
        last_month_renewed_count=last_month_renewed_count,
        monthly_revenue=monthly_revenue,
        messaging_channel=setting.messaging_channel,
        api_sent_this_month=api_sent_this_month,
        api_delivery_rate=api_delivery_rate,
        by_staff=by_staff,
    )
