"""Make member phone number nullable/optional.

Revision ID: 0004_optional_member_phone
Revises: 0003_promote_desk_to_owner
Create Date: 2026-12-05 20:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_optional_member_phone"
down_revision: Union[str, None] = "0003_promote_desk_to_owner"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("members") as batch_op:
        batch_op.alter_column("phone", existing_type=sa.String(length=20), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("members") as batch_op:
        batch_op.alter_column("phone", existing_type=sa.String(length=20), nullable=False)
