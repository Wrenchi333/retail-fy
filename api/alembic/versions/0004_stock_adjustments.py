"""stock_adjustments: opening stock, damage, loss and stock-count corrections for the inventory page

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

UUID = postgresql.UUID(as_uuid=True)

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stock_adjustments",
        sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("shop_id", UUID, nullable=False),
        sa.Column("product_id", UUID, nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("reason", sa.String(10), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", UUID, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("reason IN ('opening', 'damaged', 'lost', 'count', 'other')", name="ck_stock_adjustments_reason"),
        sa.CheckConstraint("qty <> 0", name="ck_stock_adjustments_qty_nonzero"),
        sa.ForeignKeyConstraint(["shop_id"], ["shops.id"], name="fk_stock_adjustments_shop_id_shops", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_stock_adjustments_product_id_products", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_stock_adjustments_created_by_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_stock_adjustments"),
    )
    op.create_index("ix_stock_adjustments_shop_product", "stock_adjustments", ["shop_id", "product_id"])


def downgrade() -> None:
    op.drop_table("stock_adjustments")
