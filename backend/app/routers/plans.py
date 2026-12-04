"""Membership plans CRUD endpoints."""

from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import get_current_user, require_owner
from app.database import get_db
from app.models import Plan, User
from app.schemas import PlanCreate, PlanOut, PlanUpdate

router = APIRouter(prefix="/api/plans", tags=["plans"])


@router.get("", response_model=list[PlanOut])
def list_plans(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_inactive: bool = False,
):
    """List membership plans ordered by duration."""
    stmt = select(Plan).order_by(Plan.duration_days.asc(), Plan.id.asc())
    if not include_inactive:
        stmt = stmt.where(Plan.is_active.is_(True))
    return db.scalars(stmt).all()


@router.post("", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(
    payload: PlanCreate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create a new membership plan (OWNER only)."""
    name = payload.name.strip()
    existing = db.scalar(select(Plan).where(Plan.name == name))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Plan '{name}' already exists.")

    plan = Plan(name=name, duration_days=payload.duration_days, price=payload.price, is_active=True)
    db.add(plan)
    db.flush()
    record_audit(
        db,
        owner.id,
        "CREATE_PLAN",
        "plan",
        plan.id,
        {"name": plan.name, "duration_days": plan.duration_days, "price": plan.price},
    )
    db.commit()
    db.refresh(plan)
    return plan


@router.patch("/{plan_id}", response_model=PlanOut)
def update_plan(
    plan_id: int,
    payload: PlanUpdate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Update plan price, duration, or active flag (OWNER only)."""
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found.")

    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        new_name = changes["name"].strip()
        dup = db.scalar(select(Plan).where(Plan.name == new_name, Plan.id != plan_id))
        if dup is not None:
            raise HTTPException(status_code=409, detail=f"Plan '{new_name}' already exists.")
        changes["name"] = new_name

    for k, v in changes.items():
        setattr(plan, k, v)

    record_audit(db, owner.id, "UPDATE_PLAN", "plan", plan.id, changes)
    db.commit()
    db.refresh(plan)
    return plan
