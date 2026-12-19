import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Quantity, ShopScoped, Timestamps, UUIDPk

REASONS = ("opening", "damaged", "lost", "count", "other")


class StockAdjustment(UUIDPk, ShopScoped, Timestamps, Base):
    """A change to stock that no bill records: opening stock, damage, loss or a stock-count correction.

    Stock in hand = units bought (purchase bills) − units sold (sale bills) + the sum of these.
    """

    __tablename__ = "stock_adjustments"
    __table_args__ = (
        CheckConstraint("reason IN ('opening', 'damaged', 'lost', 'count', 'other')", name="reason"),
        CheckConstraint("qty <> 0", name="qty_nonzero"),
        Index("ix_stock_adjustments_shop_product", "shop_id", "product_id"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    qty: Mapped[Decimal] = mapped_column(Quantity)  # + adds stock, − removes it
    reason: Mapped[str] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
