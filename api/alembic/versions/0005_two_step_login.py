"""users: two-step login (authenticator app codes and one-use backup codes)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("totp_secret", sa.String(32), nullable=True))
    op.add_column("users", sa.Column("totp_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("users", sa.Column("totp_last_step", sa.Integer(), nullable=True))
    op.add_column(
        "users",
        sa.Column("backup_code_hashes", postgresql.ARRAY(sa.String(64)), server_default=sa.text("'{}'"), nullable=False),
    )


def downgrade() -> None:
    for column in ("backup_code_hashes", "totp_last_step", "totp_enabled", "totp_secret"):
        op.drop_column("users", column)
