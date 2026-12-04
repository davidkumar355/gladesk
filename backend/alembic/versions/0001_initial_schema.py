"""Initial GlaDesk schema with all 8 tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-04 22:42:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_code", sa.Integer(), nullable=True),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("alternate_phone", sa.String(length=20), nullable=True),
        sa.Column("gender", sa.String(length=20), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("joined_on", sa.Date(), nullable=False),
        sa.Column("photo_path", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("whatsapp_opt_in", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("whatsapp_opt_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_members_user_code", "members", ["user_code"], unique=True)
    op.create_index("ix_members_full_name", "members", ["full_name"], unique=False)
    op.create_index("ix_members_phone", "members", ["phone"], unique=True)
    op.create_index("ix_members_is_archived", "members", ["is_archived"], unique=False)

    op.create_table(
        "plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("name", name="uq_plans_name"),
    )

    op.create_table(
        "memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("plans.id"), nullable=True),
        sa.Column("plan_name", sa.String(length=80), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("amount_due", sa.Integer(), nullable=False),
        sa.Column("status_override", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_memberships_member_id", "memberships", ["member_id"], unique=False)
    op.create_index("ix_memberships_end_date", "memberships", ["end_date"], unique=False)

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("membership_id", sa.Integer(), sa.ForeignKey("memberships.id"), nullable=False),
        sa.Column("amount_paid", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("paid_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_payments_member_id", "payments", ["member_id"], unique=False)
    op.create_index("ix_payments_membership_id", "payments", ["membership_id"], unique=False)
    op.create_index("ix_payments_paid_on", "payments", ["paid_on"], unique=False)

    op.create_table(
        "reminders_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("membership_id", sa.Integer(), sa.ForeignKey("memberships.id"), nullable=False),
        sa.Column("reminder_type", sa.String(length=20), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("generated_on", sa.Date(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("skip_reason", sa.String(length=255), nullable=True),
        sa.UniqueConstraint("membership_id", "reminder_type", name="uq_reminders_membership_type"),
    )
    op.create_index("ix_reminders_log_member_id", "reminders_log", ["member_id"], unique=False)
    op.create_index("ix_reminders_log_membership_id", "reminders_log", ["membership_id"], unique=False)
    op.create_index("ix_reminders_log_status", "reminders_log", ["status"], unique=False)
    op.create_index("ix_reminders_log_provider_message_id", "reminders_log", ["provider_message_id"], unique=False)
    op.create_index("ix_reminders_log_generated_on", "reminders_log", ["generated_on"], unique=False)

    op.create_table(
        "settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("gym_name", sa.String(length=120), nullable=False),
        sa.Column("gym_phone", sa.String(length=20), nullable=False),
        sa.Column("grace_period_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reminder_days_before", sa.String(length=50), nullable=False, server_default="5,2"),
        sa.Column("renewal_mode", sa.String(length=32), nullable=False, server_default="EXTEND_FROM_EXPIRY"),
        sa.Column("messaging_channel", sa.String(length=16), nullable=False, server_default="link"),
        sa.Column("whatsapp_templates", sa.JSON(), nullable=False),
        sa.Column("api_template_names", sa.JSON(), nullable=False),
        sa.Column("last_webhook_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    op.create_index("ix_audit_log_timestamp", "audit_log", ["timestamp"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_audit_log_timestamp", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("settings")
    op.drop_index("ix_reminders_log_generated_on", table_name="reminders_log")
    op.drop_index("ix_reminders_log_provider_message_id", table_name="reminders_log")
    op.drop_index("ix_reminders_log_status", table_name="reminders_log")
    op.drop_index("ix_reminders_log_membership_id", table_name="reminders_log")
    op.drop_index("ix_reminders_log_member_id", table_name="reminders_log")
    op.drop_table("reminders_log")
    op.drop_index("ix_payments_paid_on", table_name="payments")
    op.drop_index("ix_payments_membership_id", table_name="payments")
    op.drop_index("ix_payments_member_id", table_name="payments")
    op.drop_table("payments")
    op.drop_index("ix_memberships_end_date", table_name="memberships")
    op.drop_index("ix_memberships_member_id", table_name="memberships")
    op.drop_table("memberships")
    op.drop_table("plans")
    op.drop_index("ix_members_is_archived", table_name="members")
    op.drop_index("ix_members_phone", table_name="members")
    op.drop_index("ix_members_full_name", table_name="members")
    op.drop_index("ix_members_user_code", table_name="members")
    op.drop_table("members")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_table("users")
