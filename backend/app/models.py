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


class BiometricDevice(Base):
    """Configured Realtime RS9n biometric terminal and UI-editable ADMS settings."""

    __tablename__ = "biometric_devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="Main Gate RS9n")
    serial_number: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    firmware_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    highest_device_pin: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # UI-controllable behavior & protocol flags
    auto_sync_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    block_expired_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    honor_grace_period: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    adms_date_format: Mapped[str] = mapped_column(
        String(32), nullable=False, default="ISO_DATETIME"
    )  # ISO_DATETIME | COMPACT_DATE
    adms_block_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="BOTH"
    )  # BOTH | DISABLE_FLAG | DATE_EXPIRY
    sync_interval_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    default_finger_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enroll_retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class BiometricIdentity(Base):
    """Mapping between a GlaDesk member (or unlinked RS9n user) and an RS9n PIN."""

    __tablename__ = "biometric_identities"
    __table_args__ = (
        UniqueConstraint("device_id", "device_pin", name="uq_biometric_device_pin"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("biometric_devices.id"), nullable=False, index=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True, index=True)
    device_pin: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    device_name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    privilege: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0=Member, >0=Admin (never overwrite)
    has_fingerprint: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    finger_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    template_backup: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    access_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING_SYNC"
    )  # UNLINKED | PENDING_SYNC | ACTIVE | BLOCKED | SYNC_ERROR
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    device: Mapped["BiometricDevice"] = relationship()
    member: Mapped["Member | None"] = relationship()


class BiometricCommand(Base):
    """Outbound ADMS command queue delivered via /iclock/getrequest."""

    __tablename__ = "biometric_commands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("biometric_devices.id"), nullable=False, index=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True, index=True)
    command_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="PENDING", index=True
    )  # PENDING | SENT | ACK | FAILED | CANCELLED
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class AttendanceLog(Base):
    """Check-in punch records pushed by the RS9n terminal."""

    __tablename__ = "attendance_logs"
    __table_args__ = (
        UniqueConstraint("device_id", "device_pin", "checked_in_at", name="uq_attendance_device_pin_ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("biometric_devices.id"), nullable=False, index=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True, index=True)
    device_pin: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    verify_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="FP")  # FP | CARD | PIN | OTHER
    verify_status: Mapped[str] = mapped_column(String(16), nullable=False, default="ALLOWED")  # ALLOWED | DENIED
    raw_line: Mapped[str] = mapped_column(Text, nullable=False, default="")

    member: Mapped["Member | None"] = relationship()


class BiometricRawLog(Base):
    """Rolling diagnostic log of raw /iclock/* requests for UI inspection."""

    __tablename__ = "biometric_raw_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_sn: Mapped[str] = mapped_column(String(80), nullable=False, default="", index=True)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    path: Mapped[str] = mapped_column(String(120), nullable=False)
    query_string: Mapped[str] = mapped_column(Text, nullable=False, default="")
    body_preview: Mapped[str] = mapped_column(Text, nullable=False, default="")
    response_preview: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
