"""Search the shared GST rate table (used by the API, and later by the chatbot's gst_rate_lookup tool)."""

from decimal import Decimal

from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.orm import Session

from app.models import GstRate


def _query(q: str | None, rate: Decimal | None, category: str | None) -> Select[tuple[GstRate]]:
    stmt = select(GstRate)
    if rate is not None:
        stmt = stmt.where(GstRate.rate == rate)
    if category:
        stmt = stmt.where(func.lower(GstRate.category) == category.strip().lower())
    words = [w for w in (q or "").lower().split() if w]
    if words:
        haystack = func.lower(
            func.concat_ws(" ", GstRate.item, GstRate.category, GstRate.hsn, func.coalesce(GstRate.keywords, ""))
        )
        # Every word must appear somewhere (item, category, HSN or keywords).
        stmt = stmt.where(and_(*[haystack.contains(w, autoescape=True) for w in words]))
        first = words[0]
        item = func.lower(GstRate.item)
        stmt = stmt.order_by(
            case(
                (item.startswith(first, autoescape=True), 0),
                (item.contains(first, autoescape=True), 1),
                (func.lower(func.coalesce(GstRate.keywords, "")).contains(first, autoescape=True), 2),
                else_=3,
            )
        )
    return stmt.order_by(GstRate.sort_order, GstRate.item)


def search_rates(
    db: Session,
    q: str | None = None,
    rate: Decimal | None = None,
    category: str | None = None,
    limit: int | None = None,
) -> list[GstRate]:
    stmt = _query(q, rate, category)
    if limit:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt))


def categories(db: Session) -> list[str]:
    """Categories in display order (by their first row)."""
    stmt = select(GstRate.category).group_by(GstRate.category).order_by(func.min(GstRate.sort_order))
    return list(db.scalars(stmt))


def latest_as_of(db: Session):
    return db.scalar(select(func.max(GstRate.as_of)))

