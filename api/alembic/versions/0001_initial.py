"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
MONEY = sa.Numeric(14, 2)
PCT = sa.Numeric(5, 2)
QTY = sa.Numeric(12, 3)
TS = sa.DateTime(timezone=True)


def _id() -> sa.Column:
    return sa.Column("id", UUID, server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def _updated() -> sa.Column:
    return sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False)


def _shop(table: str) -> sa.Column:
    return sa.Column(
        "shop_id",
        UUID,
        sa.ForeignKey("shops.id", ondelete="CASCADE", name=f"fk_{table}_shop_id_shops"),
        nullable=False,
    )


def _money(name: str, nullable: bool = False) -> sa.Column:
    if nullable:
        return sa.Column(name, MONEY, nullable=True)
    return sa.Column(name, MONEY, server_default=sa.text("0"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "shops",
        _id(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("legal_name", sa.String(200)),
        sa.Column("gstin", sa.String(15)),
        sa.Column("state_code", sa.String(2), nullable=False),
        sa.Column("address", sa.Text()),
        sa.Column("phone", sa.String(20)),
        _created(),
        _updated(),
        sa.PrimaryKeyConstraint("id", name="pk_shops"),
    )

    op.create_table(
        "users",
        _id(),
        _shop("users"),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(10), server_default="owner", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_login_at", TS),
        _created(),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.CheckConstraint("role IN ('owner', 'staff')", name="ck_users_role"),
        sa.CheckConstraint("email = lower(email)", name="ck_users_email_lower"),
    )
    op.create_index("uq_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_shop_id", "users", ["shop_id"])

    op.create_table(
        "products",
        _id(),
        _shop("products"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_key", sa.String(200), nullable=False),
        sa.Column("hsn", sa.String(8)),
        sa.Column("default_gst_percent", PCT),
        sa.Column("unit", sa.String(16), server_default="pcs", nullable=False),
        _created(),
        _updated(),
        sa.PrimaryKeyConstraint("id", name="pk_products"),
    )
    op.create_index(
        "uq_products_shop_name_hsn",
        "products",
        ["shop_id", "name_key", sa.text("coalesce(hsn, '')")],
        unique=True,
    )

    op.create_table(
        "uploads",
        _id(),
        _shop("uploads"),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_uploads_created_by_users")),
        _created(),
        sa.PrimaryKeyConstraint("id", name="pk_uploads"),
    )
    op.create_index("ix_uploads_shop_sha256", "uploads", ["shop_id", "sha256"])

    op.create_table(
        "jobs",
        _id(),
        _shop("jobs"),
        sa.Column("upload_id", UUID, sa.ForeignKey("uploads.id", ondelete="CASCADE", name="fk_jobs_upload_id_uploads")),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(8), server_default="queued", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", TS),
        sa.Column("finished_at", TS),
        _created(),
        sa.PrimaryKeyConstraint("id", name="pk_jobs"),
        sa.CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="ck_jobs_status"),
    )
    op.create_index("ix_jobs_shop_status", "jobs", ["shop_id", "status"])

    op.create_table(
        "invoices",
        _id(),
        _shop("invoices"),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("invoice_number", sa.String(64)),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("party_name", sa.String(200)),
        sa.Column("party_gstin", sa.String(15)),
        sa.Column("party_state_code", sa.String(2)),
        sa.Column("supply_type", sa.String(5), server_default="intra", nullable=False),
        sa.Column("expense_category", sa.String(64)),
        _money("taxable_value"),
        _money("cgst"),
        _money("sgst"),
        _money("igst"),
        _money("tax_total"),
        _money("round_off"),
        _money("grand_total"),
        _money("printed_total", nullable=True),
        sa.Column("payment_status", sa.String(6), server_default="paid", nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("notes", sa.Text()),
        sa.Column("source", sa.String(6), server_default="manual", nullable=False),
        sa.Column("upload_id", UUID, sa.ForeignKey("uploads.id", ondelete="SET NULL", name="fk_invoices_upload_id_uploads")),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_invoices_created_by_users")),
        _created(),
        _updated(),
        sa.PrimaryKeyConstraint("id", name="pk_invoices"),
        sa.CheckConstraint("kind IN ('sale', 'purchase', 'expense')", name="ck_invoices_kind"),
        sa.CheckConstraint("supply_type IN ('intra', 'inter')", name="ck_invoices_supply_type"),
        sa.CheckConstraint("payment_status IN ('paid', 'unpaid')", name="ck_invoices_payment_status"),
        sa.CheckConstraint("source IN ('manual', 'upload', 'seed')", name="ck_invoices_source"),
    )
    op.create_index("ix_invoices_shop_date", "invoices", ["shop_id", "date"])
    op.create_index("ix_invoices_shop_kind", "invoices", ["shop_id", "kind"])

    op.create_table(
        "invoice_items",
        _id(),
        _shop("invoice_items"),
        sa.Column(
            "invoice_id",
            UUID,
            sa.ForeignKey("invoices.id", ondelete="CASCADE", name="fk_invoice_items_invoice_id_invoices"),
            nullable=False,
        ),
        sa.Column(
            "product_id", UUID, sa.ForeignKey("products.id", ondelete="SET NULL", name="fk_invoice_items_product_id_products")
        ),
        sa.Column("line_no", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("hsn", sa.String(8)),
        sa.Column("qty", QTY, nullable=False),
        sa.Column("unit", sa.String(16), server_default="pcs", nullable=False),
        sa.Column("rate_before_gst", MONEY, nullable=False),
        sa.Column("gst_percent", PCT, nullable=False),
        sa.Column("taxable_value", MONEY, nullable=False),
        _money("cgst"),
        _money("sgst"),
        _money("igst"),
        sa.Column("line_total", MONEY, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_invoice_items"),
    )
    op.create_index("ix_invoice_items_invoice_id", "invoice_items", ["invoice_id"])
    op.create_index("ix_invoice_items_shop_product", "invoice_items", ["shop_id", "product_id"])

    op.create_table(
        "chat_sessions",
        _id(),
        _shop("chat_sessions"),
        sa.Column(
            "user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_chat_sessions_user_id_users"), nullable=False
        ),
        sa.Column("title", sa.String(200), server_default="New chat", nullable=False),
        _created(),
        _updated(),
        sa.PrimaryKeyConstraint("id", name="pk_chat_sessions"),
    )
    op.create_index("ix_chat_sessions_shop_user_updated", "chat_sessions", ["shop_id", "user_id", "updated_at"])

    op.create_table(
        "chat_messages",
        _id(),
        _shop("chat_messages"),
        sa.Column(
            "session_id",
            UUID,
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE", name="fk_chat_messages_session_id_chat_sessions"),
            nullable=False,
        ),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text(), server_default="", nullable=False),
        sa.Column("tool_name", sa.String(64)),
        sa.Column("tool_payload", postgresql.JSONB()),
        _created(),
        sa.PrimaryKeyConstraint("id", name="pk_chat_messages"),
        sa.CheckConstraint("role IN ('user', 'assistant', 'tool')", name="ck_chat_messages_role"),
    )
    op.create_index("ix_chat_messages_session_created", "chat_messages", ["session_id", "created_at"])
    op.create_index("ix_chat_messages_shop_created", "chat_messages", ["shop_id", "created_at"])

    op.create_table(
        "gst_rates",
        _id(),
        sa.Column("item", sa.String(200), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("hsn", sa.String(20), nullable=False),
        sa.Column("rate", PCT, nullable=False),
        sa.Column("previous_rate", PCT),
        sa.Column("note", sa.Text()),
        sa.Column("keywords", sa.Text()),
        sa.Column("as_of", sa.Date(), nullable=False),
        _updated(),
        sa.PrimaryKeyConstraint("id", name="pk_gst_rates"),
        sa.UniqueConstraint("item", "hsn", name="uq_gst_rates_item_hsn"),
    )


def downgrade() -> None:
    for table in (
        "gst_rates",
        "chat_messages",
        "chat_sessions",
        "invoice_items",
        "invoices",
        "jobs",
        "uploads",
        "products",
        "users",
        "shops",
    ):
        op.drop_table(table)
