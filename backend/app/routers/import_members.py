"""Bulk CSV and Quick Entry diary import preview and commit endpoints."""

import csv
from datetime import date, datetime, timezone
import io
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import get_current_user
from app.database import get_db
from app.models import Member, Membership, Payment, Plan, User
from app.schemas import (
    ImportCommitOut,
    ImportCommitRequest,
    ImportPreviewOut,
    ImportPreviewRequest,
    ImportPreviewRowOut,
    ImportRowInput,
)
from app.services.history import determine_event_type_for_member
from app.services.membership import normalize_indian_phone

router = APIRouter(prefix="/api/import", tags=["import"])

DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y")


def _parse_date_flexible(raw: str) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _validate_rows(db: Session, rows: list[ImportRowInput]) -> ImportPreviewOut:
    plans = {p.name.lower(): p for p in db.scalars(select(Plan)).all()}
    existing_phones = {
        p for p in db.scalars(select(Member.phone)).all() if p is not None
    }
    existing_codes = {
        c for c in db.scalars(select(Member.user_code)).all() if c is not None
    }

    seen_phones: set[str] = set()
    seen_codes: set[int] = set()
    out_rows: list[ImportPreviewRowOut] = []

    for idx, row in enumerate(rows, start=1):
        errors: list[str] = []
        name = row.name.strip()
        if not name:
            errors.append("Name is required.")

        normalized_phone: str | None = None
        try:
            normalized_phone = normalize_indian_phone(row.phone)
            if normalized_phone in existing_phones:
                errors.append(f"Phone {normalized_phone} already exists in database.")
            elif normalized_phone in seen_phones:
                errors.append(f"Duplicate phone {normalized_phone} in import batch.")
            seen_phones.add(normalized_phone)
        except ValueError as exc:
            errors.append(str(exc))

        if row.user_code is not None:
            if row.user_code in existing_codes:
                errors.append(f"User ID #{row.user_code} already exists.")
            elif row.user_code in seen_codes:
                errors.append(f"Duplicate User ID #{row.user_code} in batch.")
            seen_codes.add(row.user_code)

        plan_obj = plans.get(row.plan.strip().lower())
        if not row.plan.strip():
            errors.append("Plan name is required.")

        s_date = _parse_date_flexible(row.start_date)
        e_date = _parse_date_flexible(row.end_date)
        if s_date is None:
            errors.append("Invalid start_date (use YYYY-MM-DD or DD MMM YYYY).")
        if e_date is None:
            errors.append("Invalid end_date (use YYYY-MM-DD or DD MMM YYYY).")
        if s_date and e_date and e_date < s_date:
            errors.append("end_date cannot be before start_date.")

        amount_paid: int | None = None
        try:
            raw_amt = str(row.amount_paid).replace("₹", "").replace(",", "").strip()
            amount_paid = int(float(raw_amt)) if raw_amt else 0
            if amount_paid < 0:
                errors.append("amount_paid cannot be negative.")
        except ValueError:
            errors.append("amount_paid must be a valid number.")

        out_rows.append(
            ImportPreviewRowOut(
                row_number=idx,
                name=name,
                phone=row.phone,
                normalized_phone=normalized_phone,
                user_code=row.user_code,
                plan=plan_obj.name if plan_obj else row.plan.strip(),
                plan_id=plan_obj.id if plan_obj else None,
                start_date=s_date,
                end_date=e_date,
                amount_paid=amount_paid,
                valid=len(errors) == 0,
                errors=errors,
            )
        )

    valid_count = sum(1 for r in out_rows if r.valid)
    return ImportPreviewOut(
        total_rows=len(out_rows),
        valid_count=valid_count,
        invalid_count=len(out_rows) - valid_count,
        rows=out_rows,
    )


@router.post("/preview", response_model=ImportPreviewOut)
def preview_import_rows(
    payload: ImportPreviewRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Validate rows from Quick Entry grid or client-parsed CSV before committing."""
    return _validate_rows(db, payload.rows)


@router.post("/preview-csv", response_model=ImportPreviewOut)
async def preview_import_csv(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
):
    """Parse and validate an uploaded CSV file (name,phone,plan,start_date,end_date,amount_paid)."""
    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="CSV file must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=422, detail="CSV file is empty or missing headers.")

    normalized_headers = {h.strip().lower() for h in reader.fieldnames if h}
    required = {"name", "phone", "plan", "start_date", "end_date", "amount_paid"}
    missing = required - normalized_headers
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"CSV missing required columns: {', '.join(sorted(missing))}",
        )

    rows: list[ImportRowInput] = []
    for raw_row in reader:
        lowered = {k.strip().lower(): (v or "").strip() for k, v in raw_row.items() if k}
        raw_code = lowered.get("user_code") or lowered.get("user_id") or ""
        user_code = int(raw_code) if raw_code.isdigit() else None
        rows.append(
            ImportRowInput(
                name=lowered.get("name", ""),
                phone=lowered.get("phone", ""),
                plan=lowered.get("plan", ""),
                start_date=lowered.get("start_date", ""),
                end_date=lowered.get("end_date", ""),
                amount_paid=lowered.get("amount_paid", "0"),
                user_code=user_code,
            )
        )

    return _validate_rows(db, rows)


@router.post("/commit", response_model=ImportCommitOut)
def commit_import_rows(
    payload: ImportCommitRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Commit validated diary/CSV rows atomically."""
    if not payload.rows:
        raise HTTPException(status_code=422, detail="No rows to import.")

    now_utc = datetime.now(timezone.utc)
    imported = 0

    for item in payload.rows:
        try:
            phone = normalize_indian_phone(item.phone)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"{item.name}: {exc}") from exc

        if db.scalar(select(Member).where(Member.phone == phone)) is not None:
            raise HTTPException(status_code=409, detail=f"Duplicate phone {phone} for {item.name}.")
        if item.user_code is not None and db.scalar(select(Member).where(Member.user_code == item.user_code)) is not None:
            raise HTTPException(status_code=409, detail=f"Duplicate User ID #{item.user_code} for {item.name}.")

        duration_days = max(1, (item.end_date - item.start_date).days + 1)
        member = Member(
            user_code=item.user_code,
            full_name=item.name.strip(),
            phone=phone,
            joined_on=item.start_date,
            whatsapp_opt_in=True,
            whatsapp_opt_in_at=now_utc,
            notes="Imported from diary/CSV",
        )
        db.add(member)
        db.flush()

        event_type = determine_event_type_for_member(db, member.id)
        membership = Membership(
            member_id=member.id,
            plan_id=item.plan_id,
            plan_name=item.plan_name,
            duration_days=duration_days,
            start_date=item.start_date,
            end_date=item.end_date,
            amount_due=item.amount_paid,
            created_by=current_user.id,
            event_type=event_type,
            note="Bulk import",
        )
        db.add(membership)
        db.flush()

        payment = Payment(
            member_id=member.id,
            membership_id=membership.id,
            amount_paid=item.amount_paid,
            method="CASH",
            paid_on=now_utc,
            received_by=current_user.id,
            note="Bulk import",
        )
        db.add(payment)
        imported += 1

    record_audit(db, current_user.id, "BULK_IMPORT", "member", None, {"imported_count": imported})
    db.commit()
    return ImportCommitOut(imported_count=imported)
