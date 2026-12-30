"""Add Realtime RS9n biometric device, identity, command queue, attendance, and raw debug tables.

Revision ID: 0005_biometric_rs9n
Revises: 0004_optional_member_phone
Create Date: 2026-12-30 22:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_biometric_rs9n"
down_revision: Union[str, None] = "0004_optional_member_phone"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "biometric_devices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False, server_default="Main Gate RS9n"),
        sa.Column("serial_number", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("firmware_info", sa.String(length=255), nullable=True),
        sa.Column("highest_device_pin", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("auto_sync_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("block_expired_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("honor_grace_period", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("adms_date_format", sa.String(length=32), nullable=False, server_default="ISO_DATETIME"),
        sa.Column("adms_block_mode", sa.String(length=32), nullable=False, server_default="BOTH"),
        sa.Column("sync_interval_sec", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("default_finger_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("enroll_retry_count", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_biometric_devices_serial_number", "biometric_devices", ["serial_number"], unique=True)

    op.create_table(
        "biometric_identities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.Integer(), nullable=True),
        sa.Column("device_pin", sa.Integer(), nullable=False),
        sa.Column("device_name", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("privilege", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("has_fingerprint", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("finger_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("template_backup", sa.JSON(), nullable=False),
        sa.Column("access_status", sa.String(length=24), nullable=False, server_default="PENDING_SYNC"),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sync_error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["biometric_devices.id"]),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "device_pin", name="uq_biometric_device_pin"),
    )
    op.create_index("ix_biometric_identities_device_id", "biometric_identities", ["device_id"])
    op.create_index("ix_biometric_identities_member_id", "biometric_identities", ["member_id"])
    op.create_index("ix_biometric_identities_device_pin", "biometric_identities", ["device_pin"])

    op.create_table(
        "biometric_commands",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.Integer(), nullable=True),
        sa.Column("command_type", sa.String(length=32), nullable=False),
        sa.Column("payload_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_code", sa.String(length=32), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["device_id"], ["biometric_devices.id"]),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_biometric_commands_device_id", "biometric_commands", ["device_id"])
    op.create_index("ix_biometric_commands_member_id", "biometric_commands", ["member_id"])
    op.create_index("ix_biometric_commands_status", "biometric_commands", ["status"])
    op.create_index("ix_biometric_commands_created_at", "biometric_commands", ["created_at"])

    op.create_table(
        "attendance_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.Integer(), nullable=True),
        sa.Column("device_pin", sa.Integer(), nullable=False),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verify_mode", sa.String(length=16), nullable=False, server_default="FP"),
        sa.Column("verify_status", sa.String(length=16), nullable=False, server_default="ALLOWED"),
        sa.Column("raw_line", sa.Text(), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["device_id"], ["biometric_devices.id"]),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "device_pin", "checked_in_at", name="uq_attendance_device_pin_ts"),
    )
    op.create_index("ix_attendance_logs_device_id", "attendance_logs", ["device_id"])
    op.create_index("ix_attendance_logs_member_id", "attendance_logs", ["member_id"])
    op.create_index("ix_attendance_logs_device_pin", "attendance_logs", ["device_pin"])
    op.create_index("ix_attendance_logs_checked_in_at", "attendance_logs", ["checked_in_at"])

    op.create_table(
        "biometric_raw_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_sn", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=120), nullable=False),
        sa.Column("query_string", sa.Text(), nullable=False, server_default=""),
        sa.Column("body_preview", sa.Text(), nullable=False, server_default=""),
        sa.Column("response_preview", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_biometric_raw_logs_device_sn", "biometric_raw_logs", ["device_sn"])
    op.create_index("ix_biometric_raw_logs_created_at", "biometric_raw_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_biometric_raw_logs_created_at", table_name="biometric_raw_logs")
    op.drop_index("ix_biometric_raw_logs_device_sn", table_name="biometric_raw_logs")
    op.drop_table("biometric_raw_logs")

    op.drop_index("ix_attendance_logs_checked_in_at", table_name="attendance_logs")
    op.drop_index("ix_attendance_logs_device_pin", table_name="attendance_logs")
    op.drop_index("ix_attendance_logs_member_id", table_name="attendance_logs")
    op.drop_index("ix_attendance_logs_device_id", table_name="attendance_logs")
    op.drop_table("attendance_logs")

    op.drop_index("ix_biometric_commands_created_at", table_name="biometric_commands")
    op.drop_index("ix_biometric_commands_status", table_name="biometric_commands")
    op.drop_index("ix_biometric_commands_member_id", table_name="biometric_commands")
    op.drop_index("ix_biometric_commands_device_id", "biometric_commands")
    op.drop_table("biometric_commands")

    op.drop_index("ix_biometric_identities_device_pin", table_name="biometric_identities")
    op.drop_index("ix_biometric_identities_member_id", table_name="biometric_identities")
    op.drop_index("ix_biometric_identities_device_id", table_name="biometric_identities")
    op.drop_table("biometric_identities")

    op.drop_index("ix_biometric_devices_serial_number", table_name="biometric_devices")
    op.drop_table("biometric_devices")
