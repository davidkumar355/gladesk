"""Promote seeded desk account to OWNER for equal partner permissions.

Revision ID: 0003_promote_desk_to_owner
Revises: 0002_account_and_history
Create Date: 2026-12-05 19:56:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_promote_desk_to_owner"
down_revision: Union[str, None] = "0002_account_and_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE users SET role = 'OWNER' WHERE LOWER(username) = 'desk'"))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE users SET role = 'STAFF' WHERE LOWER(username) = 'desk'"))
