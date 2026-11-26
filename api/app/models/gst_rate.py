from datetime import date
from decimal import Decimal

from sqlalchemy import Date, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Percent, UpdatedAt, UUIDPk


class GstRate(UUIDPk, UpdatedAt, Base):
    """Shared reference table (not shop-scoped): common retail items and their GST rate."""

    __tablename__ = "gst_rates"
    __table_args__ = (UniqueConstraint("item", "hsn", name="uq_gst_rates_item_hsn"),)

    item: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80))
    hsn: Mapped[str] = mapped_column(String(20))
    rate: Mapped[Decimal] = mapped_column(Percent)
    previous_rate: Mapped[Decimal | None] = mapped_column(Percent)
    note: Mapped[str | None] = mapped_column(Text)
    # Extra search words, e.g. "atta, flour" — used by the calculator autocomplete.
    keywords: Mapped[str | None] = mapped_column(Text)
    as_of: Mapped[date] = mapped_column(Date)
    # Display order = row order in the seed CSV (staples first, services last).
    sort_order: Mapped[int] = mapped_column(default=0, server_default=text("0"))
