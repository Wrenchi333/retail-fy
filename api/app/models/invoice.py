import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Percent, Quantity, ShopScoped, Timestamps, UpdatedAt, UUIDPk

ZERO = text("0")


class Product(UUIDPk, ShopScoped, Timestamps, UpdatedAt, Base):
    __tablename__ = "products"
    __table_args__ = (
        Index("uq_products_shop_name_hsn", "shop_id", "name_key", text("coalesce(hsn, '')"), unique=True),
    )

    name: Mapped[str] = mapped_column(String(200))
    # Lower-case, punctuation-free form used for matching invoice lines to products.
    name_key: Mapped[str] = mapped_column(String(200))
    hsn: Mapped[str | None] = mapped_column(String(8))
    default_gst_percent: Mapped[Decimal | None] = mapped_column(Percent)
    unit: Mapped[str] = mapped_column(String(16), default="pcs", server_default="pcs")


class Invoice(UUIDPk, ShopScoped, Timestamps, UpdatedAt, Base):
    """A sale, a purchase or an expense. Totals are stored, always recomputed from the lines on save."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("kind IN ('sale', 'purchase', 'expense')", name="kind"),
        CheckConstraint("supply_type IN ('intra', 'inter')", name="supply_type"),
        CheckConstraint("payment_status IN ('paid', 'unpaid')", name="payment_status"),
        CheckConstraint("source IN ('manual', 'upload', 'seed')", name="source"),
        Index("ix_invoices_shop_date", "shop_id", "date"),
        Index("ix_invoices_shop_kind", "shop_id", "kind"),
    )

    kind: Mapped[str] = mapped_column(String(10))
    invoice_number: Mapped[str | None] = mapped_column(String(64))
    date: Mapped[dt.date] = mapped_column(Date)
    party_name: Mapped[str | None] = mapped_column(String(200))
    party_gstin: Mapped[str | None] = mapped_column(String(15))
    party_state_code: Mapped[str | None] = mapped_column(String(2))
    supply_type: Mapped[str] = mapped_column(String(5), default="intra", server_default="intra")
    expense_category: Mapped[str | None] = mapped_column(String(64))

    taxable_value: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    cgst: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    sgst: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    igst: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    tax_total: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    round_off: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    grand_total: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    printed_total: Mapped[Decimal | None]

    payment_status: Mapped[str] = mapped_column(String(6), default="paid", server_default="paid")
    due_date: Mapped[dt.date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(6), default="manual", server_default="manual")
    upload_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("uploads.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    items: Mapped[list["InvoiceItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceItem.line_no"
    )


class InvoiceItem(UUIDPk, ShopScoped, Base):
    __tablename__ = "invoice_items"
    __table_args__ = (
        Index("ix_invoice_items_invoice_id", "invoice_id"),
        Index("ix_invoice_items_shop_product", "shop_id", "product_id"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    line_no: Mapped[int] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(String(200))
    hsn: Mapped[str | None] = mapped_column(String(8))
    qty: Mapped[Decimal] = mapped_column(Quantity)
    unit: Mapped[str] = mapped_column(String(16), default="pcs", server_default="pcs")
    rate_before_gst: Mapped[Decimal]
    gst_percent: Mapped[Decimal] = mapped_column(Percent)
    taxable_value: Mapped[Decimal]
    cgst: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    sgst: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    igst: Mapped[Decimal] = mapped_column(default=Decimal(0), server_default=ZERO)
    line_total: Mapped[Decimal]

    invoice: Mapped[Invoice] = relationship(back_populates="items")
