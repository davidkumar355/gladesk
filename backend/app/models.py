"""SQLAlchemy 2.x ORM models for GlaDesk."""

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


DEFAULT_WHATSAPP_TEMPLATES: dict[str, str] = {
    "T_MINUS_5": (
        "Hi {name}, this is from Gladiator. Your membership expires on {expiry_date} "
        "({days_left} days from now). Please renew to keep your access "
        "uninterrupted. Thank you!"
    ),
    "T_MINUS_2": (
        "Hi {name}, a quick reminder from Gladiator: your membership expires "
        "in 2 days on {expiry_date}. Please complete your renewal at the front "
        "desk. See you at the gym!"
    ),
    "EXPIRY_DAY": (
        "Hi {name}, your Gladiator membership expires today ({expiry_date}). "
        "Renew today to avoid any interruption at the gate."
    ),
    "OVERDUE_3": (
        "Hi {name}, your Gladiator membership expired on {expiry_date}. "
        "We'd love to have you back, so please renew whenever you're ready."
    ),
}

DEFAULT_API_TEMPLATE_NAMES: dict[str, str] = {
    "T_MINUS_5": "gymdesk_expiry_5d",
    "T_MINUS_2": "gymdesk_expiry_2d",
    "EXPIRY_DAY": "gymdesk_expiry_today",
    "OVERDUE_3": "gymdesk_overdue",
}


class User(Base):
    """Staff and owner user accounts."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="STAFF")  # OWNER | STAFF
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Member(Base):
    """Gym member profile."""

    __tablename__ = "members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_code: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True, index=True)
    alternate_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    joined_on: Mapped[date] = mapped_column(Date, nullable=False)
    photo_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    whatsapp_opt_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="member", order_by="desc(Membership.end_date), desc(Membership.id)"
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="member", order_by="desc(Payment.paid_on), desc(Payment.id)"
    )
    reminders: Mapped[list["ReminderLog"]] = relationship(
        back_populates="member", order_by="desc(ReminderLog.generated_on), desc(ReminderLog.id)"
    )


class Plan(Base):
    """Membership plans configurable by the owner."""

    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Membership(Base):
    """Individual membership period for a member."""

    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False, index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"), nullable=True)
    plan_name: Mapped[str] = mapped_column(String(80), nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount_due: Mapped[int] = mapped_column(Integer, nullable=False)
    status_override: Mapped[str | None] = mapped_column(String(20), nullable=True)  # FROZEN | None
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)  # NEW_JOIN | RENEWAL
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    edited_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    member: Mapped["Member"] = relationship(back_populates="memberships")
    plan: Mapped["Plan | None"] = relationship()
    creator: Mapped["User"] = relationship(foreign_keys=[created_by])
    editor: Mapped["User | None"] = relationship(foreign_keys=[edited_by])
    voider: Mapped["User | None"] = relationship(foreign_keys=[voided_by])


class Payment(Base):
    """Payment recorded against a membership."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False, index=True)
    membership_id: Mapped[int] = mapped_column(ForeignKey("memberships.id"), nullable=False, index=True)
    amount_paid: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)  # CASH | UPI | CARD | OTHER
    paid_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    received_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    member: Mapped["Member"] = relationship(back_populates="payments")
    membership: Mapped["Membership"] = relationship()
    receiver: Mapped["User"] = relationship()


class ReminderLog(Base):
    """Generated and dispatched WhatsApp reminders."""

    __tablename__ = "reminders_log"
    __table_args__ = (
        UniqueConstraint(
            "membership_id",
            "reminder_type",
            "target_end_date",
            name="uq_reminders_membership_type_end_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False, index=True)
    membership_id: Mapped[int] = mapped_column(ForeignKey("memberships.id"), nullable=False, index=True)
    reminder_type: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # T_MINUS_5 | T_MINUS_2 | EXPIRY_DAY | OVERDUE_3
    target_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # WHATSAPP_LINK | WHATSAPP_API
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", index=True
    )  # PENDING | SENT | DELIVERED | READ | FAILED | SKIPPED
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    skip_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    member: Mapped["Member"] = relationship(back_populates="reminders")
    membership: Mapped["Membership"] = relationship()
    sender: Mapped["User | None"] = relationship()


class Setting(Base):
    """Single-row application settings."""

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    gym_name: Mapped[str] = mapped_column(String(120), nullable=False, default="GlaDesk")
    gym_phone: Mapped[str] = mapped_column(String(20), nullable=False, default="+919876543210")
    grace_period_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reminder_days_before: Mapped[str] = mapped_column(String(50), nullable=False, default="5,2")
    renewal_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="EXTEND_FROM_EXPIRY"
    )  # EXTEND_FROM_EXPIRY | RESTART_FROM_PAYMENT_DATE
    messaging_channel: Mapped[str] = mapped_column(String(16), nullable=False, default="link")  # link | api
    whatsapp_templates: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=lambda: dict(DEFAULT_WHATSAPP_TEMPLATES)
    )
    api_template_names: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=lambda: dict(DEFAULT_API_TEMPLATE_NAMES)
    )
    last_webhook_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    """Immutable audit trail for state-changing actions."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
