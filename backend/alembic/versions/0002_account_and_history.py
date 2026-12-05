"""Add account security fields, membership history tracking, void flags, and reminder target_end_date.

Revision ID: 0002_account_and_history
Revises: 0001_initial_schema
Create Date: 2026-12-05 12:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_account_and_history"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Users: token_version and must_change_password
    op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()))

    # 2. Memberships: history, edit, and void fields (initially nullable for backfill)
    op.add_column("memberships", sa.Column("created_by", sa.Integer(), nullable=True))
    op.add_column("memberships", sa.Column("event_type", sa.String(length=20), nullable=True))
    op.add_column("memberships", sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("memberships", sa.Column("edited_by", sa.Integer(), nullable=True))
    op.add_column("memberships", sa.Column("note", sa.Text(), nullable=False, server_default=""))
    op.add_column("memberships", sa.Column("is_voided", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("memberships", sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("memberships", sa.Column("voided_by", sa.Integer(), nullable=True))
    op.add_column("memberships", sa.Column("void_reason", sa.Text(), nullable=True))

    # 3. Payments: void flag
    op.add_column("payments", sa.Column("is_voided", sa.Boolean(), nullable=False, server_default=sa.false()))

    # 4. Reminders: target_end_date (initially nullable for backfill)
    op.add_column("reminders_log", sa.Column("target_end_date", sa.Date(), nullable=True))

    # 5. Backfill existing rows cleanly without losing data
    conn = op.get_bind()

    first_owner_id = conn.execute(
        sa.text("SELECT id FROM users WHERE role = 'OWNER' ORDER BY id ASC LIMIT 1")
    ).scalar()
    if first_owner_id is None:
        first_owner_id = conn.execute(sa.text("SELECT id FROM users ORDER BY id ASC LIMIT 1")).scalar()

    membership_rows = conn.execute(
        sa.text("SELECT id, member_id FROM memberships ORDER BY member_id ASC, start_date ASC, id ASC")
    ).fetchall()

    seen_members: set[int] = set()
    for m_id, member_id in membership_rows:
        if member_id not in seen_members:
            seen_members.add(member_id)
            ev_type = "NEW_JOIN"
        else:
            ev_type = "RENEWAL"

        pay_receiver = conn.execute(
            sa.text("SELECT received_by FROM payments WHERE membership_id = :mid ORDER BY id ASC LIMIT 1"),
            {"mid": m_id},
        ).scalar()

        if pay_receiver is not None:
            conn.execute(
                sa.text(
                    "UPDATE memberships SET created_by = :uid, event_type = :ev WHERE id = :mid"
                ),
                {"uid": pay_receiver, "ev": ev_type, "mid": m_id},
            )
        else:
            conn.execute(
                sa.text(
                    "UPDATE memberships SET created_by = :uid, event_type = :ev, note = 'backfilled' WHERE id = :mid"
                ),
                {"uid": first_owner_id, "ev": ev_type, "mid": m_id},
            )

    reminder_rows = conn.execute(
        sa.text(
            "SELECT r.id, m.end_date FROM reminders_log r JOIN memberships m ON r.membership_id = m.id"
        )
    ).fetchall()
    for r_id, end_date in reminder_rows:
        conn.execute(
            sa.text("UPDATE reminders_log SET target_end_date = :ed WHERE id = :rid"),
            {"ed": end_date, "rid": r_id},
        )

    # 6. Enforce NOT NULL, FKs, indexes, and updated unique constraint
    with op.batch_alter_table("memberships") as batch_op:
        batch_op.alter_column("created_by", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("event_type", existing_type=sa.String(length=20), nullable=False)
        batch_op.create_foreign_key("fk_memberships_created_by_users", "users", ["created_by"], ["id"])
        batch_op.create_foreign_key("fk_memberships_edited_by_users", "users", ["edited_by"], ["id"])
        batch_op.create_foreign_key("fk_memberships_voided_by_users", "users", ["voided_by"], ["id"])
        batch_op.create_index("ix_memberships_created_by", ["created_by"], unique=False)
        batch_op.create_index("ix_memberships_is_voided", ["is_voided"], unique=False)

    op.create_index("ix_payments_is_voided", "payments", ["is_voided"], unique=False)

    with op.batch_alter_table("reminders_log") as batch_op:
        batch_op.alter_column("target_end_date", existing_type=sa.Date(), nullable=False)
        batch_op.drop_constraint("uq_reminders_membership_type", type_="unique")
        batch_op.create_unique_constraint(
            "uq_reminders_membership_type_end_date",
            ["membership_id", "reminder_type", "target_end_date"],
        )


def downgrade() -> None:
    with op.batch_alter_table("reminders_log") as batch_op:
        batch_op.drop_constraint("uq_reminders_membership_type_end_date", type_="unique")
        batch_op.create_unique_constraint(
            "uq_reminders_membership_type",
            ["membership_id", "reminder_type"],
        )
        batch_op.drop_column("target_end_date")

    op.drop_index("ix_payments_is_voided", table_name="payments")
    with op.batch_alter_table("payments") as batch_op:
        batch_op.drop_column("is_voided")

    with op.batch_alter_table("memberships") as batch_op:
        batch_op.drop_index("ix_memberships_is_voided")
        batch_op.drop_index("ix_memberships_created_by")
        batch_op.drop_constraint("fk_memberships_voided_by_users", type_="foreignkey")
        batch_op.drop_constraint("fk_memberships_edited_by_users", type_="foreignkey")
        batch_op.drop_constraint("fk_memberships_created_by_users", type_="foreignkey")
        batch_op.drop_column("void_reason")
        batch_op.drop_column("voided_by")
        batch_op.drop_column("voided_at")
        batch_op.drop_column("is_voided")
        batch_op.drop_column("note")
        batch_op.drop_column("edited_by")
        batch_op.drop_column("edited_at")
        batch_op.drop_column("event_type")
        batch_op.drop_column("created_by")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("must_change_password")
        batch_op.drop_column("token_version")
