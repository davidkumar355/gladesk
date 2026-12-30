"""Members CRUD, photo upload, freeze/unfreeze, and renewal endpoints."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import get_current_user, require_owner
from app.config import get_config
from app.database import get_db
from app.models import Member, Membership, Payment, Plan, ReminderLog, User
from app.presenters import build_member_summary, get_latest_membership, serialize_membership
from app.schemas import (
    MemberCreate,
    MemberDetail,
    MemberReminderItem,
    MemberSummary,
    MemberUpdate,
    MembershipOut,
    PaymentOut,
    RenewPreviewOut,
    RenewRequest,
)
from app.services.biometric import get_next_shared_user_code, sync_member_after_change
from app.services.history import (
    _ensure_utc,
    can_view_history_entry,
    determine_event_type_for_member,
    serialize_history_entry,
)
from app.services.membership import (
    STATUS_FROZEN,
    compute_renewal_dates,
    get_reminder_window_days,
    normalize_indian_phone,
    today_ist,
)
from app.services.reminders import get_or_create_settings

router = APIRouter(prefix="/api/members", tags=["members"])

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024


def _normalize_or_422(raw_phone: str) -> str:
    try:
        return normalize_indian_phone(raw_phone)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _resolve_plan_or_custom(
    db: Session,
    plan_id: int | None,
    custom_months: int | None,
    custom_price: int | None,
) -> tuple[int | None, str, int, int]:
    """Resolve (plan_id, plan_name, duration_days, default_price) for New Member."""
    if plan_id is not None:
        plan = db.get(Plan, plan_id)
        if plan is None or not plan.is_active:
            raise HTTPException(status_code=404, detail="Selected plan not found or inactive.")
        return plan.id, plan.name, plan.duration_days, plan.price

    if custom_months is not None:
        duration_days = custom_months * 30
        price = custom_price if custom_price is not None else 0
        return None, f"Custom ({custom_months} mo)", duration_days, price

    raise HTTPException(
        status_code=422,
        detail="Select a plan or provide custom_months for a custom plan.",
    )


def _get_member_or_404(db: Session, member_id: int) -> Member:
    member = db.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found.")
    return member


@router.get("/next-code")
def get_next_user_code(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Suggest the next available sequential #User ID across GlaDesk and RS9n."""
    return {"next_user_code": get_next_shared_user_code(db)}


@router.get("", response_model=list[MemberSummary])
def list_members(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    q: str = Query(default="", max_length=100),
    status_filter: str = Query(default="ALL", alias="status"),
    include_archived: bool = False,
):
    """List members with instant search (name, +91 phone, #user_code) and status filtering."""
    setting = get_or_create_settings(db)
    today = today_ist()
    window = get_reminder_window_days(setting.reminder_days_before)
    grace = setting.grace_period_days

    stmt = select(Member)
    if not include_archived:
        stmt = stmt.where(Member.is_archived.is_(False))
    members = db.scalars(stmt).all()

    query_raw = q.strip().lower()
    query_digits = "".join(ch for ch in query_raw if ch.isdigit())
    code_query = query_raw.lstrip("#")
    target_status = status_filter.strip().upper()

    results: list[MemberSummary] = []
    for member in members:
        if query_raw:
            name_match = query_raw in member.full_name.lower()
            phone_match = bool(query_digits and member.phone and query_digits in member.phone)
            code_match = (
                member.user_code is not None
                and code_query.isdigit()
                and code_query in str(member.user_code)
            )
            if not (name_match or phone_match or code_match):
                continue

        latest = get_latest_membership(db, member.id)
        summary = build_member_summary(member, latest, today, grace, window)

        if target_status != "ALL":
            if summary.current_membership is None:
                continue
            if summary.current_membership.computed_status != target_status:
                continue

        results.append(summary)

    results.sort(
        key=lambda m: (
            m.current_membership.end_date if m.current_membership else date.max,
            m.full_name.lower(),
        )
    )
    return results


@router.post("", response_model=MemberDetail, status_code=status.HTTP_201_CREATED)
def create_member(
    payload: MemberCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create a member, initial membership, and payment atomically."""
    normalized_phone = (
        _normalize_or_422(payload.phone)
        if payload.phone is not None and payload.phone.strip()
        else None
    )
    alt_phone = (
        _normalize_or_422(payload.alternate_phone)
        if payload.alternate_phone is not None and payload.alternate_phone.strip()
        else None
    )

    if normalized_phone is not None:
        existing = db.scalar(select(Member).where(Member.phone == normalized_phone))
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": f"Phone {normalized_phone} already belongs to {existing.full_name}.",
                    "existing_member": {
                        "id": existing.id,
                        "full_name": existing.full_name,
                        "phone": existing.phone,
                        "user_code": existing.user_code,
                        "is_archived": existing.is_archived,
                    },
                },
            )

    if payload.user_code is not None:
        code_dup = db.scalar(select(Member).where(Member.user_code == payload.user_code))
        if code_dup is not None:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": f"User ID #{payload.user_code} is already assigned to {code_dup.full_name}.",
                    "existing_member": {
                        "id": code_dup.id,
                        "full_name": code_dup.full_name,
                        "phone": code_dup.phone,
                        "user_code": code_dup.user_code,
                    },
                },
            )

    plan_id, plan_name, duration_days, default_price = _resolve_plan_or_custom(
        db, payload.plan_id, payload.custom_months, payload.custom_price
    )
    today = today_ist()
    start_date = payload.start_date or today
    end_date = (
        payload.end_date
        if payload.end_date is not None
        else start_date + timedelta(days=duration_days - 1)
    )
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="End date cannot be earlier than start date.")
    actual_duration_days = (end_date - start_date).days + 1
    now_utc = datetime.now(timezone.utc)

    member = Member(
        user_code=payload.user_code,
        full_name=payload.full_name.strip(),
        phone=normalized_phone,
        alternate_phone=alt_phone,
        gender=payload.gender.strip() if payload.gender else None,
        date_of_birth=payload.date_of_birth,
        joined_on=start_date,
        notes=payload.notes.strip(),
        whatsapp_opt_in=payload.whatsapp_opt_in,
        whatsapp_opt_in_at=now_utc if payload.whatsapp_opt_in else None,
        is_archived=False,
    )
    db.add(member)
    db.flush()

    membership = Membership(
        member_id=member.id,
        plan_id=plan_id,
        plan_name=plan_name,
        duration_days=actual_duration_days,
        start_date=start_date,
        end_date=end_date,
        amount_due=default_price if plan_id is not None else payload.amount_paid,
        created_by=current_user.id,
        event_type=determine_event_type_for_member(db, member.id),
        note=payload.payment_note.strip() or f"Initial {plan_name} membership",
    )
    db.add(membership)
    db.flush()

    payment = Payment(
        member_id=member.id,
        membership_id=membership.id,
        amount_paid=payload.amount_paid,
        method=payload.method,
        paid_on=now_utc,
        received_by=current_user.id,
        note=payload.payment_note.strip() or f"Initial {plan_name} membership",
    )
    db.add(payment)

    record_audit(
        db,
        current_user.id,
        "CREATE_MEMBER",
        "member",
        member.id,
        {
            "full_name": member.full_name,
            "phone": member.phone,
            "user_code": member.user_code,
            "plan_name": plan_name,
            "amount_paid": payload.amount_paid,
        },
    )
    db.commit()
    sync_member_after_change(db, member.id, current_user.id, "CREATE_MEMBER")
    return get_member_detail(member.id, current_user, db)


@router.get("/{member_id}", response_model=MemberDetail)
def get_member_detail(
    member_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Fetch full member profile with memberships, payments, reminders, and history."""
    member = _get_member_or_404(db, member_id)
    setting = get_or_create_settings(db)
    today = today_ist()
    window = get_reminder_window_days(setting.reminder_days_before)
    grace = setting.grace_period_days

    all_memberships = db.scalars(
        select(Membership)
        .where(Membership.member_id == member.id)
        .order_by(Membership.end_date.desc(), Membership.id.desc())
    ).all()
    active_memberships = [m for m in all_memberships if not m.is_voided]
    serialized_memberships: list[MembershipOut] = [
        serialize_membership(m, today, grace, window) for m in active_memberships
    ]

    payments = db.scalars(
        select(Payment)
        .where(Payment.member_id == member.id, Payment.is_voided.is_(False))
        .order_by(Payment.paid_on.desc(), Payment.id.desc())
    ).all()
    user_names = {
        u.id: u.name
        for u in db.scalars(select(User).where(User.id.in_({p.received_by for p in payments}))).all()
    } if payments else {}

    serialized_payments = [
        PaymentOut(
            id=p.id,
            member_id=p.member_id,
            membership_id=p.membership_id,
            amount_paid=p.amount_paid,
            method=p.method,
            paid_on=p.paid_on,
            received_by=p.received_by,
            received_by_name=user_names.get(p.received_by),
            note=p.note,
            is_voided=p.is_voided,
        )
        for p in payments
    ]

    # History section sorted newest first by created_at DESC, filtered by single visibility rule
    history_rows = sorted(
        [m for m in all_memberships if can_view_history_entry(m, current_user)],
        key=lambda m: (_ensure_utc(m.created_at), m.id),
        reverse=True,
    )
    serialized_history = [serialize_history_entry(db, m) for m in history_rows]

    reminders = db.scalars(
        select(ReminderLog)
        .where(ReminderLog.member_id == member.id)
        .order_by(ReminderLog.generated_on.desc(), ReminderLog.id.desc())
    ).all()
    serialized_reminders = [
        MemberReminderItem(
            id=r.id,
            reminder_type=r.reminder_type,
            channel=r.channel,
            status=r.status,
            generated_on=r.generated_on,
            sent_at=r.sent_at,
            delivered_at=r.delivered_at,
            error_code=r.error_code,
            error_message=r.error_message,
            skip_reason=r.skip_reason,
        )
        for r in reminders
    ]

    return MemberDetail(
        id=member.id,
        user_code=member.user_code,
        full_name=member.full_name,
        phone=member.phone,
        alternate_phone=member.alternate_phone,
        gender=member.gender,
        date_of_birth=member.date_of_birth,
        joined_on=member.joined_on,
        photo_path=member.photo_path,
        notes=member.notes,
        whatsapp_opt_in=member.whatsapp_opt_in,
        whatsapp_opt_in_at=member.whatsapp_opt_in_at,
        is_archived=member.is_archived,
        created_at=member.created_at,
        updated_at=member.updated_at,
        current_membership=serialized_memberships[0] if serialized_memberships else None,
        memberships=serialized_memberships,
        payments=serialized_payments,
        reminders=serialized_reminders,
        history=serialized_history,
    )


@router.patch("/{member_id}", response_model=MemberDetail)
def update_member(
    member_id: int,
    payload: MemberUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Update member profile details."""
    member = _get_member_or_404(db, member_id)
    changes = payload.model_dump(exclude_unset=True)

    if "phone" in changes:
        raw_phone = changes["phone"]
        if raw_phone is not None and raw_phone.strip():
            normalized = _normalize_or_422(raw_phone)
            dup = db.scalar(select(Member).where(Member.phone == normalized, Member.id != member_id))
            if dup is not None:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": f"Phone {normalized} already belongs to {dup.full_name}.",
                        "existing_member": {"id": dup.id, "full_name": dup.full_name, "phone": dup.phone},
                    },
                )
            changes["phone"] = normalized
        else:
            changes["phone"] = None

    if "alternate_phone" in changes:
        changes["alternate_phone"] = (
            _normalize_or_422(changes["alternate_phone"]) if changes["alternate_phone"] else None
        )

    if "user_code" in changes and changes["user_code"] is not None:
        code_dup = db.scalar(
            select(Member).where(Member.user_code == changes["user_code"], Member.id != member_id)
        )
        if code_dup is not None:
            raise HTTPException(
                status_code=409,
                detail=f"User ID #{changes['user_code']} already belongs to {code_dup.full_name}.",
            )

    if "whatsapp_opt_in" in changes and changes["whatsapp_opt_in"] is not None:
        if changes["whatsapp_opt_in"] and not member.whatsapp_opt_in:
            member.whatsapp_opt_in_at = datetime.now(timezone.utc)
        elif not changes["whatsapp_opt_in"]:
            member.whatsapp_opt_in_at = None

    for field, val in changes.items():
        if field in ("full_name", "notes") and isinstance(val, str):
            val = val.strip()
        setattr(member, field, val)

    record_audit(db, current_user.id, "UPDATE_MEMBER", "member", member.id, changes)
    db.commit()
    if "full_name" in changes or "user_code" in changes:
        sync_member_after_change(db, member.id, current_user.id, "UPDATE_MEMBER")
    return get_member_detail(member.id, current_user, db)


@router.delete("/{member_id}", response_model=MemberDetail)
def archive_member(
    member_id: int,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Soft-delete (archive) a member (OWNER only). Never hard-deletes."""
    member = _get_member_or_404(db, member_id)
    member.is_archived = True
    record_audit(db, owner.id, "ARCHIVE_MEMBER", "member", member.id, {"full_name": member.full_name})
    db.commit()
    sync_member_after_change(db, member.id, owner.id, "ARCHIVE_MEMBER")
    return get_member_detail(member.id, owner, db)


@router.post("/{member_id}/photo", response_model=MemberDetail)
async def upload_member_photo(
    member_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
):
    """Upload a member profile photo stored locally under uploads/photos/."""
    member = _get_member_or_404(db, member_id)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Photo must be JPG, PNG, or WEBP.")

    data = await file.read()
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=422, detail="Photo exceeds 5 MB limit.")

    cfg = get_config()
    photos_dir = Path(cfg.upload_dir) / "photos"
    photos_dir.mkdir(parents=True, exist_ok=True)
    filename = f"member_{member.id}_{uuid.uuid4().hex[:8]}{ext}"
    dest = photos_dir / filename
    dest.write_bytes(data)

    member.photo_path = f"/uploads/photos/{filename}"
    record_audit(db, current_user.id, "UPLOAD_PHOTO", "member", member.id, {"photo_path": member.photo_path})
    db.commit()
    return get_member_detail(member.id, current_user, db)


@router.post("/{member_id}/freeze", response_model=MemberDetail)
def freeze_membership(
    member_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Set status_override = FROZEN on the member's current membership."""
    member = _get_member_or_404(db, member_id)
    latest = get_latest_membership(db, member.id)
    if latest is None:
        raise HTTPException(status_code=400, detail="Member has no membership to freeze.")
    latest.status_override = STATUS_FROZEN
    record_audit(db, current_user.id, "FREEZE_MEMBERSHIP", "membership", latest.id, {"member_id": member.id})
    db.commit()
    sync_member_after_change(db, member.id, current_user.id, "FREEZE_MEMBERSHIP")
    return get_member_detail(member.id, current_user, db)


@router.post("/{member_id}/unfreeze", response_model=MemberDetail)
def unfreeze_membership(
    member_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Clear status_override on the member's current membership."""
    member = _get_member_or_404(db, member_id)
    latest = get_latest_membership(db, member.id)
    if latest is None:
        raise HTTPException(status_code=400, detail="Member has no membership to unfreeze.")
    latest.status_override = None
    record_audit(db, current_user.id, "UNFREEZE_MEMBERSHIP", "membership", latest.id, {"member_id": member.id})
    db.commit()
    sync_member_after_change(db, member.id, current_user.id, "UNFREEZE_MEMBERSHIP")
    return get_member_detail(member.id, current_user, db)


@router.get("/{member_id}/renew-preview", response_model=RenewPreviewOut)
def preview_renewal(
    member_id: int,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    plan_id: int | None = None,
    custom_months: int | None = Query(default=None, ge=1, le=60),
    custom_price: int | None = Query(default=None, ge=0, le=1_000_000),
    payment_date: date | None = None,
):
    """Preview computed start_date and end_date before confirming renewal."""
    member = _get_member_or_404(db, member_id)
    resolved_plan_id, plan_name, duration_days, price = _resolve_plan_or_custom(
        db, plan_id, custom_months, custom_price
    )

    setting = get_or_create_settings(db)
    latest = get_latest_membership(db, member.id)
    pay_date = payment_date or today_ist()
    start_date, end_date = compute_renewal_dates(
        current_end_date=latest.end_date if latest else None,
        payment_date=pay_date,
        duration_days=duration_days,
        renewal_mode=setting.renewal_mode,
    )
    return RenewPreviewOut(
        member_id=member.id,
        plan_id=resolved_plan_id,
        plan_name=plan_name,
        duration_days=duration_days,
        price=price,
        renewal_mode=setting.renewal_mode,
        start_date=start_date,
        end_date=end_date,
    )


@router.post("/{member_id}/renew", response_model=MemberDetail)
def renew_membership(
    member_id: int,
    payload: RenewRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create a renewed membership and record the payment atomically."""
    member = _get_member_or_404(db, member_id)
    if member.is_archived:
        raise HTTPException(status_code=400, detail="Archived member cannot be renewed.")

    resolved_plan_id, plan_name, duration_days, default_price = _resolve_plan_or_custom(
        db, payload.plan_id, payload.custom_months, payload.custom_price
    )

    setting = get_or_create_settings(db)
    latest = get_latest_membership(db, member.id)
    pay_date = payload.payment_date or today_ist()
    calc_start, calc_end = compute_renewal_dates(
        current_end_date=latest.end_date if latest else None,
        payment_date=pay_date,
        duration_days=duration_days,
        renewal_mode=setting.renewal_mode,
    )

    start_date = payload.start_date if payload.start_date is not None else calc_start
    if payload.end_date is not None:
        end_date = payload.end_date
    elif payload.start_date is not None:
        end_date = start_date + timedelta(days=duration_days - 1)
    else:
        end_date = calc_end

    if end_date < start_date:
        raise HTTPException(status_code=422, detail="End date cannot be earlier than start date.")
    actual_duration_days = (end_date - start_date).days + 1

    event_type = determine_event_type_for_member(db, member.id)
    new_membership = Membership(
        member_id=member.id,
        plan_id=resolved_plan_id,
        plan_name=plan_name,
        duration_days=actual_duration_days,
        start_date=start_date,
        end_date=end_date,
        amount_due=default_price if resolved_plan_id is not None else payload.amount_paid,
        created_by=current_user.id,
        event_type=event_type,
        note=payload.note.strip() or f"Renewal ({plan_name})",
    )
    db.add(new_membership)
    db.flush()

    payment = Payment(
        member_id=member.id,
        membership_id=new_membership.id,
        amount_paid=payload.amount_paid,
        method=payload.method,
        paid_on=datetime.now(timezone.utc),
        received_by=current_user.id,
        note=payload.note.strip() or f"Renewal ({plan_name})",
    )
    db.add(payment)

    record_audit(
        db,
        current_user.id,
        "RENEW_MEMBERSHIP",
        "membership",
        new_membership.id,
        {
            "member_id": member.id,
            "plan_name": plan_name,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "amount_paid": payload.amount_paid,
            "method": payload.method,
        },
    )
    db.commit()
    sync_member_after_change(db, member.id, current_user.id, "RENEW_MEMBERSHIP")
    return get_member_detail(member.id, current_user, db)
