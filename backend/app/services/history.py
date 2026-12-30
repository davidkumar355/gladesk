"""Membership history visibility, validation, edit preview, transactional edit, and void services."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.models import AuditLog, Member, Membership, Payment, Plan, ReminderLog, User
from app.schemas import (
    HistoryEditPreviewOut,
    HistoryEditPreviewRequest,
    HistoryEditRequest,
    HistoryEditTrailItem,
    HistoryEntryDetailOut,
    HistoryEntryOut,
    HistoryFieldDiff,
)
from app.services.membership import (
    IST,
    RENEWAL_RESTART,
    compute_membership_status,
    compute_renewal_dates,
    format_ist_date,
    get_reminder_window_days,
    today_ist,
)
from app.services.biometric import sync_member_after_change
from app.services.reminders import get_or_create_settings


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def apply_history_visibility_filter(stmt, current_user: User):
    """Single backend permission rule: OWNER sees all, STAFF sees only entries they created."""
    if current_user.role != "OWNER":
        return stmt.where(Membership.created_by == current_user.id)
    return stmt


def can_view_history_entry(membership: Membership, current_user: User) -> bool:
    """Evaluate single backend visibility rule on a single membership entry."""
    return current_user.role == "OWNER" or membership.created_by == current_user.id


def determine_event_type_for_member(db: Session, member_id: int) -> str:
    """Earliest non-voided membership is NEW_JOIN; any subsequent one is RENEWAL."""
    existing = db.scalar(
        select(Membership.id)
        .where(Membership.member_id == member_id, Membership.is_voided.is_(False))
        .limit(1)
    )
    return "RENEWAL" if existing is not None else "NEW_JOIN"


def get_linked_payment(db: Session, membership_id: int) -> Payment | None:
    """Fetch the primary payment linked to a membership."""
    return db.scalar(
        select(Payment)
        .where(Payment.membership_id == membership_id)
        .order_by(Payment.id.asc())
        .limit(1)
    )


def evaluate_edit_permission(
    membership: Membership,
    member: Member,
    current_user: User,
    now_utc: datetime | None = None,
) -> tuple[bool, str | None]:
    """Return (can_edit, disabled_reason) enforcing OWNER/STAFF/24h/archived/voided rules."""
    if member.is_archived:
        return False, "Archived members' history is read-only."
    if membership.is_voided:
        return False, "Voided entries cannot be edited."
    if current_user.role == "OWNER":
        return True, None
    if membership.created_by != current_user.id:
        return False, "You can only edit entries you created."
    ref_now = now_utc or datetime.now(timezone.utc)
    if ref_now - _ensure_utc(membership.created_at) > timedelta(hours=24):
        return False, "Ask the owner to edit this entry."
    return True, None


def serialize_history_entry(
    db: Session,
    membership: Membership,
    users_map: dict[int, User] | None = None,
    payment: Payment | None = None,
) -> HistoryEntryOut:
    """Serialize a Membership + linked Payment + User names into HistoryEntryOut."""
    member = membership.member
    if payment is None:
        payment = get_linked_payment(db, membership.id)

    if users_map is None:
        user_ids = {membership.created_by}
        if membership.edited_by:
            user_ids.add(membership.edited_by)
        if membership.voided_by:
            user_ids.add(membership.voided_by)
        users_map = {
            u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()
        }

    creator = users_map.get(membership.created_by)
    editor = users_map.get(membership.edited_by) if membership.edited_by else None
    voider = users_map.get(membership.voided_by) if membership.voided_by else None

    return HistoryEntryOut(
        id=membership.id,
        member_id=member.id,
        member_name=member.full_name,
        member_phone=member.phone,
        member_user_code=member.user_code,
        member_is_archived=member.is_archived,
        event_type=membership.event_type,  # type: ignore[arg-type]
        plan_id=membership.plan_id,
        plan_name=membership.plan_name,
        duration_days=membership.duration_days,
        start_date=membership.start_date,
        end_date=membership.end_date,
        amount_paid=payment.amount_paid if payment else membership.amount_due,
        method=payment.method if payment else "CASH",  # type: ignore[arg-type]
        note=membership.note or (payment.note if payment else ""),
        created_at=membership.created_at,
        created_by=membership.created_by,
        created_by_name=creator.name if creator else f"User #{membership.created_by}",
        created_by_is_active=creator.is_active if creator else False,
        edited_at=membership.edited_at,
        edited_by=membership.edited_by,
        edited_by_name=editor.name if editor else None,
        is_voided=membership.is_voided,
        voided_at=membership.voided_at,
        voided_by_name=voider.name if voider else None,
        void_reason=membership.void_reason,
    )


def _build_edit_trail(db: Session, membership_id: int) -> list[HistoryEditTrailItem]:
    audits = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.entity == "membership",
            AuditLog.entity_id == membership_id,
            AuditLog.action.in_(("EDIT_HISTORY_ENTRY", "VOID_HISTORY_ENTRY")),
        )
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
    ).all()
    user_ids = {a.user_id for a in audits if a.user_id is not None}
    users_map = (
        {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )

    trail: list[HistoryEditTrailItem] = []
    for a in audits:
        details: dict[str, Any] = a.details or {}
        editor = users_map.get(a.user_id) if a.user_id else None
        trail.append(
            HistoryEditTrailItem(
                id=a.id,
                action=a.action,
                timestamp=a.timestamp,
                editor_id=a.user_id,
                editor_name=editor.name if editor else "System",
                reason=str(details.get("reason") or ""),
                before=details.get("before") or {},
                after=details.get("after") or {},
                end_date_overridden=bool(details.get("end_date_overridden", False)),
            )
        )
    return trail


def get_history_entry_detail(
    db: Session,
    membership_id: int,
    current_user: User,
) -> HistoryEntryDetailOut:
    """Return full history entry detail, edit permission status, and audit edit trail."""
    membership = db.get(Membership, membership_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="History entry not found.")
    if not can_view_history_entry(membership, current_user):
        raise HTTPException(status_code=403, detail="You do not have access to this history entry.")

    entry = serialize_history_entry(db, membership)
    can_edit, disabled_reason = evaluate_edit_permission(membership, membership.member, current_user)
    trail = _build_edit_trail(db, membership.id)
    latest_edit_reason = next(
        (item.reason for item in trail if item.action == "EDIT_HISTORY_ENTRY" and item.reason),
        None,
    )

    return HistoryEntryDetailOut(
        entry=entry,
        can_edit=can_edit,
        edit_disabled_reason=disabled_reason,
        can_void=(current_user.role == "OWNER" and not membership.is_voided and not membership.member.is_archived),
        latest_edit_reason=latest_edit_reason,
        edit_trail=trail,
    )


def _validate_and_compute_edit(
    db: Session,
    membership: Membership,
    payload: HistoryEditPreviewRequest,
    current_user: User,
) -> tuple[dict[str, Any], HistoryEditPreviewOut]:
    """Validate an edit request and return (resolved_fields, before_after_preview)."""
    member = membership.member
    can_edit, disabled_reason = evaluate_edit_permission(membership, member, current_user)
    if not can_edit:
        raise HTTPException(status_code=403, detail=disabled_reason)

    if payload.processed_by is not None and payload.processed_by != membership.created_by:
        if current_user.role != "OWNER":
            raise HTTPException(status_code=403, detail="Staff cannot change 'Processed by'.")
        target_user = db.get(User, payload.processed_by)
        if target_user is None:
            raise HTTPException(status_code=404, detail="Selected processed-by user not found.")

    payment = get_linked_payment(db, membership.id)
    today = today_ist()
    setting = get_or_create_settings(db)
    window = get_reminder_window_days(setting.reminder_days_before)

    # Resolve plan
    if payload.plan_id is not None and payload.plan_id != membership.plan_id:
        plan = db.get(Plan, payload.plan_id)
        if plan is None:
            raise HTTPException(status_code=404, detail="Selected plan not found.")
        new_plan_id: int | None = plan.id
        new_plan_name = plan.name
        new_duration_days = plan.duration_days
        new_amount_due = plan.price
    else:
        new_plan_id = membership.plan_id
        new_plan_name = membership.plan_name
        new_duration_days = membership.duration_days
        new_amount_due = membership.amount_due

    new_start_date = payload.start_date if payload.start_date is not None else membership.start_date
    if new_start_date > today + timedelta(days=7):
        raise HTTPException(
            status_code=422,
            detail="Start date cannot be more than 7 days in the future.",
        )

    # Recompute end_date using existing pure renewal function
    _, computed_end_date = compute_renewal_dates(
        current_end_date=None,
        payment_date=new_start_date,
        duration_days=new_duration_days,
        renewal_mode=RENEWAL_RESTART,
    )

    if payload.manual_end_date is not None:
        if current_user.role != "OWNER" and payload.manual_end_date != computed_end_date:
            raise HTTPException(status_code=403, detail="Only the owner can manually override end date.")
        final_end_date = payload.manual_end_date
    else:
        final_end_date = computed_end_date

    if final_end_date < new_start_date:
        raise HTTPException(status_code=422, detail="End date cannot be earlier than start date.")

    end_date_overridden = final_end_date != computed_end_date

    new_amount_paid = (
        payload.amount_paid
        if payload.amount_paid is not None
        else (payment.amount_paid if payment else membership.amount_due)
    )
    if new_amount_paid < 0:
        raise HTTPException(status_code=422, detail="Amount paid must be zero or positive.")

    new_method = payload.method if payload.method is not None else (payment.method if payment else "CASH")
    new_note = (
        payload.note.strip()
        if payload.note is not None
        else (membership.note or (payment.note if payment else ""))
    )
    new_processed_by = payload.processed_by if payload.processed_by is not None else membership.created_by

    # Validate no overlap with other non-voided memberships of the same member
    other_memberships = db.scalars(
        select(Membership)
        .where(
            Membership.member_id == member.id,
            Membership.id != membership.id,
            Membership.is_voided.is_(False),
        )
        .order_by(Membership.end_date.desc(), Membership.id.desc())
    ).all()

    for other in other_memberships:
        if other.start_date <= final_end_date and new_start_date <= other.end_date:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Date range {format_ist_date(new_start_date)} → {format_ist_date(final_end_date)} "
                    f"overlaps with existing {other.plan_name} membership "
                    f"({format_ist_date(other.start_date)} → {format_ist_date(other.end_date)})."
                ),
            )

    # Compute overall resulting current membership & dependent membership check
    later_memberships = [
        o
        for o in other_memberships
        if o.start_date > membership.start_date or (o.start_date == membership.start_date and o.id > membership.id)
    ]
    # Simulate all non-voided memberships after edit to find the latest end_date
    simulated = [(other.end_date, other.id, other.status_override) for other in other_memberships]
    simulated.append((final_end_date, membership.id, membership.status_override))
    simulated.sort(key=lambda t: (t[0], t[1]), reverse=True)
    resulting_end_date, resulting_mid, resulting_override = simulated[0]

    resulting_status = compute_membership_status(
        end_date=resulting_end_date,
        status_override=resulting_override,
        today=today,
        grace_period_days=setting.grace_period_days,
        reminder_window_days=window,
    )

    if later_memberships and final_end_date < membership.end_date and resulting_end_date < today:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Cannot push membership end to {format_ist_date(final_end_date)} (earlier than today): "
                f"later memberships depend on it and member status would become {resulting_status}."
            ),
        )

    # Check if this is the member's current membership and end_date changed -> pending reminders affected
    current_latest = db.scalar(
        select(Membership)
        .where(Membership.member_id == member.id, Membership.is_voided.is_(False))
        .order_by(Membership.end_date.desc(), Membership.id.desc())
        .limit(1)
    )
    is_current_membership = current_latest is not None and current_latest.id == membership.id
    end_date_changed = final_end_date != membership.end_date
    pending_to_skip = 0
    if is_current_membership and end_date_changed:
        pending_to_skip = len(
            db.scalars(
                select(ReminderLog.id).where(
                    ReminderLog.membership_id == membership.id,
                    ReminderLog.status == "PENDING",
                )
            ).all()
        )

    # Build before/after diffs
    changes: list[HistoryFieldDiff] = []
    if new_plan_name != membership.plan_name:
        changes.append(
            HistoryFieldDiff(field="plan", label="Plan", before=membership.plan_name, after=new_plan_name)
        )
    if new_start_date != membership.start_date:
        changes.append(
            HistoryFieldDiff(
                field="start_date",
                label="Start Date",
                before=format_ist_date(membership.start_date),
                after=format_ist_date(new_start_date),
            )
        )
    if final_end_date != membership.end_date:
        changes.append(
            HistoryFieldDiff(
                field="end_date",
                label="End Date" + (" (Manual)" if end_date_overridden else ""),
                before=format_ist_date(membership.end_date),
                after=format_ist_date(final_end_date),
            )
        )
    old_amt = payment.amount_paid if payment else membership.amount_due
    if new_amount_paid != old_amt:
        changes.append(
            HistoryFieldDiff(
                field="amount_paid",
                label="Amount Paid",
                before=f"₹{old_amt:,}",
                after=f"₹{new_amount_paid:,}",
            )
        )
    old_method = payment.method if payment else "CASH"
    if new_method != old_method:
        changes.append(
            HistoryFieldDiff(field="method", label="Payment Method", before=old_method, after=new_method)
        )
    old_note = membership.note or (payment.note if payment else "")
    if new_note != old_note:
        changes.append(
            HistoryFieldDiff(field="note", label="Note", before=old_note or "—", after=new_note or "—")
        )
    if new_processed_by != membership.created_by:
        old_u = db.get(User, membership.created_by)
        new_u = db.get(User, new_processed_by)
        changes.append(
            HistoryFieldDiff(
                field="processed_by",
                label="Processed By",
                before=old_u.name if old_u else str(membership.created_by),
                after=new_u.name if new_u else str(new_processed_by),
            )
        )

    effect_parts = [f"Resulting member status: {resulting_status} (current end {format_ist_date(resulting_end_date)})"]
    if pending_to_skip > 0:
        effect_parts.append(
            f"{pending_to_skip} pending reminder(s) will be marked skipped and regenerated on next run"
        )
    if later_memberships:
        effect_parts.append(f"{len(later_memberships)} later membership(s) present on member")

    resolved = {
        "plan_id": new_plan_id,
        "plan_name": new_plan_name,
        "duration_days": new_duration_days,
        "amount_due": new_amount_due,
        "start_date": new_start_date,
        "end_date": final_end_date,
        "end_date_overridden": end_date_overridden,
        "amount_paid": new_amount_paid,
        "method": new_method,
        "note": new_note,
        "processed_by": new_processed_by,
        "is_current_membership": is_current_membership,
        "end_date_changed": end_date_changed,
        "payment": payment,
    }
    preview = HistoryEditPreviewOut(
        computed_end_date=computed_end_date,
        final_end_date=final_end_date,
        end_date_overridden=end_date_overridden,
        resulting_member_status=resulting_status,
        pending_reminders_to_skip=pending_to_skip,
        changes=changes,
        effect_summary="; ".join(effect_parts),
    )
    return resolved, preview


def preview_history_edit(
    db: Session,
    membership_id: int,
    payload: HistoryEditPreviewRequest,
    current_user: User,
) -> HistoryEditPreviewOut:
    """Validate proposed edit and return before/after diff without committing."""
    membership = db.get(Membership, membership_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="History entry not found.")
    _, preview = _validate_and_compute_edit(db, membership, payload, current_user)
    return preview


def apply_history_edit(
    db: Session,
    membership_id: int,
    payload: HistoryEditRequest,
    current_user: User,
) -> HistoryEntryDetailOut:
    """Atomically edit a membership + linked payment, skip stale PENDING reminders, and audit."""
    reason = payload.edit_reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="Edit reason is mandatory.")

    membership = db.get(Membership, membership_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="History entry not found.")

    resolved, _ = _validate_and_compute_edit(db, membership, payload, current_user)
    payment: Payment | None = resolved["payment"]

    before_snapshot = {
        "plan_id": membership.plan_id,
        "plan_name": membership.plan_name,
        "start_date": membership.start_date.isoformat(),
        "end_date": membership.end_date.isoformat(),
        "amount_paid": payment.amount_paid if payment else membership.amount_due,
        "method": payment.method if payment else "CASH",
        "note": membership.note or (payment.note if payment else ""),
        "created_by": membership.created_by,
    }

    now_utc = datetime.now(timezone.utc)
    start_changed = resolved["start_date"] != membership.start_date

    try:
        membership.plan_id = resolved["plan_id"]
        membership.plan_name = resolved["plan_name"]
        membership.duration_days = resolved["duration_days"]
        membership.amount_due = resolved["amount_due"]
        membership.start_date = resolved["start_date"]
        membership.end_date = resolved["end_date"]
        membership.note = resolved["note"]
        membership.created_by = resolved["processed_by"]
        membership.edited_at = now_utc
        membership.edited_by = current_user.id

        if payment is not None:
            payment.amount_paid = resolved["amount_paid"]
            payment.method = resolved["method"]
            payment.received_by = resolved["processed_by"]
            if resolved["note"]:
                payment.note = resolved["note"]
            if start_changed:
                orig_ist_time = (
                    payment.paid_on.astimezone(IST).time()
                    if payment.paid_on.tzinfo
                    else payment.paid_on.replace(tzinfo=timezone.utc).astimezone(IST).time()
                )
                new_ist_dt = datetime.combine(resolved["start_date"], orig_ist_time, tzinfo=IST)
                payment.paid_on = new_ist_dt.astimezone(timezone.utc)

        db.flush()

        # Skip stale PENDING reminders if current membership's end_date changed
        if resolved["is_current_membership"] and resolved["end_date_changed"]:
            pending_rows = db.scalars(
                select(ReminderLog).where(
                    ReminderLog.membership_id == membership.id,
                    ReminderLog.status == "PENDING",
                )
            ).all()
            for r in pending_rows:
                r.status = "SKIPPED"
                r.skip_reason = "membership edited"

        after_snapshot = {
            "plan_id": membership.plan_id,
            "plan_name": membership.plan_name,
            "start_date": membership.start_date.isoformat(),
            "end_date": membership.end_date.isoformat(),
            "amount_paid": resolved["amount_paid"],
            "method": resolved["method"],
            "note": membership.note,
            "created_by": membership.created_by,
        }

        record_audit(
            db,
            current_user.id,
            "EDIT_HISTORY_ENTRY",
            "membership",
            membership.id,
            {
                "reason": reason,
                "before": before_snapshot,
                "after": after_snapshot,
                "end_date_overridden": resolved["end_date_overridden"],
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    sync_member_after_change(db, membership.member_id, current_user.id, "EDIT_HISTORY_ENTRY")
    return get_history_entry_detail(db, membership.id, current_user)


def void_history_entry(
    db: Session,
    membership_id: int,
    reason: str,
    owner: User,
) -> HistoryEntryDetailOut:
    """Void a membership and its linked payment atomically (OWNER only, never hard-deletes)."""
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise HTTPException(status_code=422, detail="Void reason is mandatory.")

    membership = db.get(Membership, membership_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="History entry not found.")
    if membership.is_voided:
        raise HTTPException(status_code=400, detail="Entry is already voided.")

    now_utc = datetime.now(timezone.utc)
    payment = get_linked_payment(db, membership.id)

    try:
        membership.is_voided = True
        membership.voided_at = now_utc
        membership.voided_by = owner.id
        membership.void_reason = cleaned_reason

        if payment is not None:
            payment.is_voided = True

        pending_rows = db.scalars(
            select(ReminderLog).where(
                ReminderLog.membership_id == membership.id,
                ReminderLog.status == "PENDING",
            )
        ).all()
        for r in pending_rows:
            r.status = "SKIPPED"
            r.skip_reason = "membership voided"

        record_audit(
            db,
            owner.id,
            "VOID_HISTORY_ENTRY",
            "membership",
            membership.id,
            {
                "reason": cleaned_reason,
                "before": {"is_voided": False, "amount_paid": payment.amount_paid if payment else 0},
                "after": {"is_voided": True, "amount_paid": 0},
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    sync_member_after_change(db, membership.member_id, owner.id, "VOID_HISTORY_ENTRY")
    return get_history_entry_detail(db, membership.id, owner)
