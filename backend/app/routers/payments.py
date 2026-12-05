"""Payments listing endpoint."""

from typing import Annotated
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Payment, User
from app.schemas import PaymentOut

router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.get("", response_model=list[PaymentOut])
def list_payments(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    member_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """List recent payments, optionally filtered by member_id."""
    stmt = (
        select(Payment)
        .where(Payment.is_voided.is_(False))
        .order_by(Payment.paid_on.desc(), Payment.id.desc())
        .limit(limit)
    )
    if member_id is not None:
        stmt = stmt.where(Payment.member_id == member_id)
    payments = db.scalars(stmt).all()

    user_ids = {p.received_by for p in payments}
    user_names = (
        {u.id: u.name for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )

    return [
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
