"""Pydantic v2 request and response schemas for GlaDesk API."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator


PaymentMethod = Literal["CASH", "UPI", "CARD", "OTHER"]
RenewalMode = Literal["EXTEND_FROM_EXPIRY", "RESTART_FROM_PAYMENT_DATE"]
MessagingChannelType = Literal["link", "api"]
UserRole = Literal["OWNER", "STAFF"]


# --- Auth & Users ---

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    name: str
    username: str
    role: UserRole
    is_active: bool

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class StaffCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    role: UserRole = "STAFF"


class StaffUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=4, max_length=128)
    role: UserRole | None = None
    is_active: bool | None = None


# --- Plans ---

class PlanOut(BaseModel):
    id: int
    name: str
    duration_days: int
    price: int
    is_active: bool

    model_config = {"from_attributes": True}


class PlanCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    duration_days: int = Field(ge=1, le=3650)
    price: int = Field(ge=0, le=1_000_000)


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    price: int | None = Field(default=None, ge=0, le=1_000_000)
    is_active: bool | None = None


# --- Members, Memberships, Payments ---

class MemberCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    user_code: int | None = Field(default=None, ge=1, le=9_999_999)
    phone: str = Field(min_length=10, max_length=25)
    alternate_phone: str | None = Field(default=None, max_length=25)
    gender: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    notes: str = Field(default="", max_length=1000)
    whatsapp_opt_in: bool = True

    # Plan selection (either preset plan_id or custom_months + custom_price)
    plan_id: int | None = None
    custom_months: int | None = Field(default=None, ge=1, le=60)
    custom_price: int | None = Field(default=None, ge=0, le=1_000_000)

    start_date: date | None = None
    amount_paid: int = Field(ge=0, le=1_000_000)
    method: PaymentMethod = "UPI"
    payment_note: str = Field(default="", max_length=500)


class MemberUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    user_code: int | None = Field(default=None, ge=1, le=9_999_999)
    phone: str | None = Field(default=None, min_length=10, max_length=25)
    alternate_phone: str | None = Field(default=None, max_length=25)
    gender: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    whatsapp_opt_in: bool | None = None


class MembershipOut(BaseModel):
    id: int
    member_id: int
    plan_id: int | None
    plan_name: str
    duration_days: int
    start_date: date
    end_date: date
    amount_due: int
    status_override: str | None
    computed_status: str
    days_delta: int
    created_at: datetime


class PaymentOut(BaseModel):
    id: int
    member_id: int
    membership_id: int
    amount_paid: int
    method: PaymentMethod
    paid_on: datetime
    received_by: int
    received_by_name: str | None = None
    note: str


class MemberSummary(BaseModel):
    id: int
    user_code: int | None
    full_name: str
    phone: str
    photo_path: str | None
    whatsapp_opt_in: bool
    is_archived: bool
    current_membership: MembershipOut | None


class MemberReminderItem(BaseModel):
    id: int
    reminder_type: str
    channel: str
    status: str
    generated_on: date
    sent_at: datetime | None
    delivered_at: datetime | None
    error_code: str | None
    error_message: str | None
    skip_reason: str | None


class MemberDetail(BaseModel):
    id: int
    user_code: int | None
    full_name: str
    phone: str
    alternate_phone: str | None
    gender: str | None
    date_of_birth: date | None
    joined_on: date
    photo_path: str | None
    notes: str
    whatsapp_opt_in: bool
    whatsapp_opt_in_at: datetime | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    current_membership: MembershipOut | None
    memberships: list[MembershipOut]
    payments: list[PaymentOut]
    reminders: list[MemberReminderItem]


class RenewPreviewOut(BaseModel):
    member_id: int
    plan_id: int
    plan_name: str
    duration_days: int
    price: int
    renewal_mode: RenewalMode
    start_date: date
    end_date: date


class RenewRequest(BaseModel):
    plan_id: int
    payment_date: date | None = None
    amount_paid: int = Field(ge=0, le=1_000_000)
    method: PaymentMethod = "UPI"
    note: str = Field(default="", max_length=500)


# --- Reminders ---

class ReminderOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    member_user_code: int | None
    member_phone: str
    membership_id: int
    plan_name: str
    expiry_date: date
    days_delta: int
    reminder_type: str
    channel: str
    status: str
    provider_message_id: str | None
    attempts: int
    error_code: str | None
    error_message: str | None
    generated_on: date
    sent_at: datetime | None
    delivered_at: datetime | None
    skip_reason: str | None
    message_preview: str
    wa_url: str | None = None


class ReminderCounts(BaseModel):
    pending: int
    sent: int
    failed: int
    skipped: int


class RemindersListOut(BaseModel):
    messaging_channel: MessagingChannelType
    counts: ReminderCounts
    items: list[ReminderOut]


class SkipReminderRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=255)


class DirectLinkRequest(BaseModel):
    member_id: int
    reminder_type: str | None = None


class DirectLinkOut(BaseModel):
    wa_url: str
    message_text: str


# --- Dashboard & Reports ---

class DashboardRow(BaseModel):
    member_id: int
    user_code: int | None
    full_name: str
    phone: str
    plan_name: str
    end_date: date
    days_delta: int
    status: str


class FailedReminderBannerItem(BaseModel):
    reminder_id: int
    member_name: str
    error_code: str | None
    error_message: str | None


class DashboardOut(BaseModel):
    active_count: int
    expiring_5d_count: int
    expired_count: int
    collected_today: int
    collected_month: int
    pending_reminders_count: int
    messaging_channel: MessagingChannelType
    failed_24h_count: int
    failed_24h_errors: list[FailedReminderBannerItem]
    expiring_2d: list[DashboardRow]
    expiring_5d: list[DashboardRow]
    expired_pending: list[DashboardRow]


class MonthlyRevenuePoint(BaseModel):
    month: str  # YYYY-MM
    label: str  # e.g. Dec 2026
    total: int


class ReportsOut(BaseModel):
    month_label: str
    total_collected: int
    by_method: dict[str, int]
    new_joins: int
    renewals: int
    lapses: int
    retention_percent: float
    last_month_expired_total: int
    last_month_renewed_count: int
    monthly_revenue: list[MonthlyRevenuePoint]
    messaging_channel: MessagingChannelType
    api_sent_this_month: int | None = None
    api_delivery_rate: float | None = None


# --- Settings ---

class SettingsOut(BaseModel):
    gym_name: str
    gym_phone: str
    grace_period_days: int
    reminder_days_before: str
    renewal_mode: RenewalMode
    messaging_channel: MessagingChannelType
    whatsapp_templates: dict[str, str]
    api_template_names: dict[str, str]
    last_webhook_at: datetime | None
    missing_whatsapp_env_vars: list[str]


class SettingsUpdate(BaseModel):
    gym_name: str | None = Field(default=None, min_length=1, max_length=120)
    gym_phone: str | None = Field(default=None, min_length=10, max_length=25)
    grace_period_days: int | None = Field(default=None, ge=0, le=60)
    reminder_days_before: str | None = Field(default=None, max_length=50)
    renewal_mode: RenewalMode | None = None
    messaging_channel: MessagingChannelType | None = None
    whatsapp_templates: dict[str, str] | None = None
    api_template_names: dict[str, str] | None = None

    @field_validator("reminder_days_before")
    @classmethod
    def validate_reminder_days(cls, v: str | None) -> str | None:
        if v is None:
            return v
        parts = [p.strip() for p in v.split(",") if p.strip()]
        for p in parts:
            if not p.isdigit() or int(p) <= 0 or int(p) > 60:
                raise ValueError("reminder_days_before must be comma-separated integers between 1 and 60.")
        return ",".join(parts)


class TestMessageRequest(BaseModel):
    phone: str = Field(min_length=10, max_length=25)


# --- Bulk Import ---

class ImportRowInput(BaseModel):
    name: str
    phone: str
    plan: str
    start_date: str
    end_date: str
    amount_paid: str | int = 0
    user_code: int | None = None


class ImportPreviewRequest(BaseModel):
    rows: list[ImportRowInput]


class ImportPreviewRowOut(BaseModel):
    row_number: int
    name: str
    phone: str
    normalized_phone: str | None
    user_code: int | None
    plan: str
    plan_id: int | None
    start_date: date | None
    end_date: date | None
    amount_paid: int | None
    valid: bool
    errors: list[str]


class ImportPreviewOut(BaseModel):
    total_rows: int
    valid_count: int
    invalid_count: int
    rows: list[ImportPreviewRowOut]


class ImportCommitRow(BaseModel):
    name: str
    phone: str
    user_code: int | None = None
    plan_id: int | None = None
    plan_name: str
    start_date: date
    end_date: date
    amount_paid: int = Field(ge=0)


class ImportCommitRequest(BaseModel):
    rows: list[ImportCommitRow]


class ImportCommitOut(BaseModel):
    imported_count: int
