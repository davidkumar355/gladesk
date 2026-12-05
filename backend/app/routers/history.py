"""History tab, entry detail, transactional edit, and void endpoints."""

from calendar import monthrange
from collections import defaultdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Membership, Payment, User
from app.schemas import (
    HistoryEditPreviewOut,
    HistoryEditPreviewRequest,
    HistoryEditRequest,
    HistoryEntryDetailOut,
    HistoryEntryOut,
    HistoryListOut,
    HistoryPerUserOut,
    HistoryStaffOption,
    HistorySummaryOut,
    HistoryVoidRequest,
)
from app.auth import get_current_user, require_owner
from app.services.history import (
    apply_history_edit,
    apply_history_visibility_filter,
    get_history_entry_detail,
    preview_history_edit,
    serialize_history_entry,
    void_history_entry,
)
from app.services.membership import to_ist_date, today_ist

router = APIRouter(prefix="/api/history", tags=["history"])


def default_month_bounds(today: date | None = None) -> tuple[date, date]:
    ref = today or today_ist()
    start = date(ref.year, ref.month, 1)
    end = date(ref.year, ref.month, monthrange(ref.year, ref.month)[1])
    return start, end


@router.get("", response_model=HistoryListOut)
def list_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    start_date: date | None = None,
    end_date: date | None = None,
    event_type: str = Query(default="ALL"),
    processed_by: int | None = None,
    method: str = Query(default="ALL"),
    q: str = Query(default="", max_length=100),
):
    """Return chronological membership events (newest first) with backend role filtering."""
    default_start, default_end = default_month_bounds()
    s_date = start_date or default_start
    e_date = end_date or default_end

    stmt = select(Membership).order_by(Membership.created_at.desc(), Membership.id.desc())
    stmt = apply_history_visibility_filter(stmt, current_user)
    if current_user.role == "OWNER" and processed_by is not None:
        stmt = stmt.where(Membership.created_by == processed_by)

    memberships = db.scalars(stmt).all()

    all_users = {u.id: u for u in db.scalars(select(User).order_by(User.name.asc())).all()}
    mship_ids = [m.id for m in memberships]
    payments_by_mship: dict[int, Payment] = {}
    if mship_ids:
        for p in db.scalars(
            select(Payment).where(Payment.membership_id.in_(mship_ids)).order_by(Payment.id.asc())
        ).all():
            payments_by_mship.setdefault(p.membership_id, p)

    ev_filter = event_type.strip().upper()
    method_filter = method.strip().upper()
    q_raw = q.strip().lower()
    q_digits = "".join(ch for ch in q_raw if ch.isdigit())

    items: list[HistoryEntryOut] = []
    per_user_counts: dict[int, dict[str, int]] = defaultdict(lambda: {"events": 0, "amount": 0})
    new_members = 0
    renewals = 0
    total_collected = 0

    for m in memberships:
        created_ist = to_ist_date(m.created_at)
        if created_ist < s_date or created_ist > e_date:
            continue
        if ev_filter != "ALL" and m.event_type != ev_filter:
            continue

        payment = payments_by_mship.get(m.id)
        entry_method = payment.method if payment else "CASH"
        if method_filter != "ALL" and entry_method != method_filter:
            continue

        member = m.member
        if q_raw:
            name_hit = q_raw in member.full_name.lower()
            phone_hit = bool(q_digits and member.phone and q_digits in member.phone)
            if not (name_hit or phone_hit):
                continue

        entry = serialize_history_entry(db, m, users_map=all_users, payment=payment)
        items.append(entry)

        if not entry.is_voided:
            if entry.event_type == "NEW_JOIN":
                new_members += 1
            else:
                renewals += 1
            total_collected += entry.amount_paid
            per_user_counts[entry.created_by]["events"] += 1
            per_user_counts[entry.created_by]["amount"] += entry.amount_paid

    per_user = [
        HistoryPerUserOut(
            user_id=uid,
            name=all_users[uid].name if uid in all_users else f"User #{uid}",
            is_active=all_users[uid].is_active if uid in all_users else False,
            events=stats["events"],
            amount_collected=stats["amount"],
        )
        for uid, stats in sorted(
            per_user_counts.items(), key=lambda kv: kv[1]["amount"], reverse=True
        )
    ]

    staff_options = (
        [
            HistoryStaffOption(id=u.id, name=u.name, is_active=u.is_active)
            for u in all_users.values()
        ]
        if current_user.role == "OWNER"
        else []
    )

    return HistoryListOut(
        start_date=s_date,
        end_date=e_date,
        items=items,
        summary=HistorySummaryOut(
            total_events=sum(1 for it in items if not it.is_voided),
            new_members=new_members,
            renewals=renewals,
            total_collected=total_collected,
            per_user=per_user,
        ),
        staff_options=staff_options,
    )


@router.get("/{membership_id}", response_model=HistoryEntryDetailOut)
def get_history_detail(
    membership_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Return a single history entry with edit permission state and audit edit trail."""
    return get_history_entry_detail(db, membership_id, current_user)


@router.post("/{membership_id}/edit-preview", response_model=HistoryEditPreviewOut)
def preview_history_entry_edit(
    membership_id: int,
    payload: HistoryEditPreviewRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Validate an edit and return before/after field comparison and status effect."""
    return preview_history_edit(db, membership_id, payload, current_user)


@router.patch("/{membership_id}", response_model=HistoryEntryDetailOut)
def edit_history_entry(
    membership_id: int,
    payload: HistoryEditRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Atomically edit a membership and its linked payment with full audit logging."""
    return apply_history_edit(db, membership_id, payload, current_user)


@router.post("/{membership_id}/void", response_model=HistoryEntryDetailOut)
def void_history_entry_endpoint(
    membership_id: int,
    payload: HistoryVoidRequest,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Void a membership and its linked payment (OWNER only)."""
    return void_history_entry(db, membership_id, payload.reason, owner)
