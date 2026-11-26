"""Sales, profit & loss and GST aggregation — done in SQL, always bound to one shop_id.

Definitions (cash basis, no stock adjustment):
  sales       = taxable value of sale invoices (pre-tax)
  purchases   = taxable value of purchases (+ any GST that can't be claimed, i.e. supplier has no GSTIN)
  expenses    = same rule for expense invoices
  gross profit = sales − purchases;  net profit = gross profit − expenses;  margin = net profit / sales
  output GST  = GST on sales;  input tax credit (ITC) = GST on purchases/expenses from GSTIN-registered parties
  net GST payable = output GST − ITC (negative = credit carried forward)
"""

import datetime as dt
import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.dates import add_months, fy_label, fy_start, month_start, today_ist, week_start

Period = Literal["daily", "weekly", "monthly", "annual"]
ZERO = Decimal("0.00")

# SQL for each period's bucket start (a date). FY = 1 April of the year in which (date − 3 months) falls.
_BUCKET_SQL = {
    "daily": "i.date",
    "weekly": "date_trunc('week', i.date)::date",  # Postgres weeks start on Monday
    "monthly": "date_trunc('month', i.date)::date",
    "annual": "make_date(extract(year from i.date - interval '3 months')::int, 4, 1)",
}
_STEP = {"daily": "1 day", "weekly": "1 week", "monthly": "1 month", "annual": "1 year"}

_COST = "i.taxable_value + CASE WHEN i.party_gstin IS NULL THEN i.tax_total ELSE 0 END"
_SUMS = f"""
    COALESCE(SUM(i.taxable_value) FILTER (WHERE i.kind = 'sale'), 0)                                   AS sales,
    COALESCE(SUM({_COST}) FILTER (WHERE i.kind = 'purchase'), 0)                                       AS purchases,
    COALESCE(SUM({_COST}) FILTER (WHERE i.kind = 'expense'), 0)                                        AS expenses,
    COALESCE(SUM(i.tax_total) FILTER (WHERE i.kind = 'sale'), 0)                                       AS output_gst,
    COALESCE(SUM(i.tax_total) FILTER (WHERE i.kind <> 'sale' AND i.party_gstin IS NOT NULL), 0)        AS itc,
    COUNT(*) FILTER (WHERE i.kind = 'sale')                                                            AS sale_count
"""


def _pct(num: Decimal, den: Decimal) -> Decimal | None:
    if not den:
        return None
    return (num / den * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


@dataclass
class Figures:
    sales: Decimal = ZERO
    purchases: Decimal = ZERO
    expenses: Decimal = ZERO
    output_gst: Decimal = ZERO
    itc: Decimal = ZERO
    sale_count: int = 0

    @property
    def gross_profit(self) -> Decimal:
        return self.sales - self.purchases

    @property
    def net_profit(self) -> Decimal:
        return self.gross_profit - self.expenses

    @property
    def margin_pct(self) -> Decimal | None:
        return _pct(self.net_profit, self.sales)

    @property
    def net_gst_payable(self) -> Decimal:
        return self.output_gst - self.itc

    def __add__(self, other: "Figures") -> "Figures":
        return Figures(
            self.sales + other.sales,
            self.purchases + other.purchases,
            self.expenses + other.expenses,
            self.output_gst + other.output_gst,
            self.itc + other.itc,
            self.sale_count + other.sale_count,
        )

    def as_dict(self) -> dict:
        return {
            "sales": self.sales,
            "purchases": self.purchases,
            "expenses": self.expenses,
            "gross_profit": self.gross_profit,
            "net_profit": self.net_profit,
            "margin_pct": self.margin_pct,
            "output_gst": self.output_gst,
            "itc": self.itc,
            "net_gst_payable": self.net_gst_payable,
            "sale_count": self.sale_count,
        }


def _figures(row) -> Figures:
    return Figures(
        Decimal(row.sales), Decimal(row.purchases), Decimal(row.expenses),
        Decimal(row.output_gst), Decimal(row.itc), int(row.sale_count),
    )


def totals_between(db: Session, shop_id: uuid.UUID, start: dt.date, end: dt.date) -> Figures:
    """Figures for start..end inclusive."""
    row = db.execute(
        text(f"SELECT {_SUMS} FROM invoices i WHERE i.shop_id = :shop AND i.date BETWEEN :start AND :end"),
        {"shop": shop_id, "start": start, "end": end},
    ).one()
    return _figures(row)


@dataclass
class Bucket:
    start: dt.date
    end: dt.date
    label: str
    figures: Figures


@dataclass
class PLReport:
    period: Period
    start: dt.date
    end: dt.date
    buckets: list[Bucket] = field(default_factory=list)

    @property
    def totals(self) -> Figures:
        total = Figures()
        for b in self.buckets:
            total = total + b.figures
        return total


def _range(db: Session, shop_id: uuid.UUID, period: Period, today: dt.date) -> tuple[dt.date, dt.date]:
    """First bucket start and last bucket start."""
    if period == "daily":
        return today - dt.timedelta(days=29), today
    if period == "weekly":
        last = week_start(today)
        return last - dt.timedelta(weeks=11), last
    if period == "monthly":
        last = month_start(today)
        return add_months(last, -11), last
    # annual: up to 5 financial years, starting no earlier than the shop's first invoice
    last = fy_start(today)
    first_date = db.execute(text("SELECT MIN(date) FROM invoices WHERE shop_id = :shop"), {"shop": shop_id}).scalar()
    first = fy_start(first_date) if first_date else last
    return max(first, last.replace(year=last.year - 4)), last


def _bucket_end(period: Period, start: dt.date) -> dt.date:
    if period == "daily":
        return start
    if period == "weekly":
        return start + dt.timedelta(days=6)
    if period == "monthly":
        return add_months(start, 1) - dt.timedelta(days=1)
    return start.replace(year=start.year + 1) - dt.timedelta(days=1)


def _label(period: Period, start: dt.date) -> str:
    if period == "daily":
        return f"{start.day} {start:%b}"
    if period == "weekly":
        end = start + dt.timedelta(days=6)
        return f"{start.day} {start:%b}–{end.day} {end:%b}" if start.month != end.month else f"{start.day}–{end.day} {start:%b}"
    if period == "monthly":
        return f"{start:%b %Y}"
    return fy_label(start)


def profit_and_loss(db: Session, shop_id: uuid.UUID, period: Period, today: dt.date | None = None) -> PLReport:
    today = today or today_ist()
    first, last = _range(db, shop_id, period, today)
    end = min(_bucket_end(period, last), today)
    sql = f"""
        WITH buckets AS (
            SELECT generate_series(CAST(:first AS date), CAST(:last AS date), CAST(:step AS interval))::date AS b
        ),
        agg AS (
            SELECT {_BUCKET_SQL[period]} AS b, {_SUMS}
            FROM invoices i
            WHERE i.shop_id = :shop AND i.date BETWEEN :first AND :end
            GROUP BY 1
        )
        SELECT buckets.b,
               COALESCE(agg.sales, 0) AS sales, COALESCE(agg.purchases, 0) AS purchases,
               COALESCE(agg.expenses, 0) AS expenses, COALESCE(agg.output_gst, 0) AS output_gst,
               COALESCE(agg.itc, 0) AS itc, COALESCE(agg.sale_count, 0) AS sale_count
        FROM buckets LEFT JOIN agg ON agg.b = buckets.b
        ORDER BY buckets.b
    """
    rows = db.execute(text(sql), {"shop": shop_id, "first": first, "last": last, "end": end, "step": _STEP[period]})
    report = PLReport(period=period, start=first, end=end)
    for row in rows:
        start = row.b
        report.buckets.append(Bucket(start, min(_bucket_end(period, start), today), _label(period, start), _figures(row)))
    return report


@dataclass
class ProductStat:
    product_id: uuid.UUID
    name: str
    unit: str
    units_sold: Decimal
    revenue: Decimal
    avg_sell: Decimal | None
    avg_buy: Decimal | None
    margin_pct: Decimal | None
    gross_profit: Decimal | None


def product_performance(db: Session, shop_id: uuid.UUID, start: dt.date, end: dt.date) -> list[ProductStat]:
    """Per product in start..end: units, revenue, average buy vs sell price (pre-tax) and margin.

    Average buy price uses purchases in the same range, falling back to all purchases up to `end`.
    """
    sql = """
        WITH lines AS (
            SELECT ii.product_id, i.kind, i.date, ii.qty, ii.taxable_value
            FROM invoice_items ii JOIN invoices i ON i.id = ii.invoice_id
            WHERE ii.shop_id = :shop AND i.shop_id = :shop AND ii.product_id IS NOT NULL AND i.date <= :end
        )
        SELECT p.id, p.name, p.unit,
               COALESCE(SUM(l.qty) FILTER (WHERE l.kind = 'sale' AND l.date >= :start), 0)           AS units_sold,
               COALESCE(SUM(l.taxable_value) FILTER (WHERE l.kind = 'sale' AND l.date >= :start), 0) AS revenue,
               SUM(l.qty) FILTER (WHERE l.kind = 'purchase' AND l.date >= :start)                     AS bought_qty,
               SUM(l.taxable_value) FILTER (WHERE l.kind = 'purchase' AND l.date >= :start)           AS bought_value,
               SUM(l.qty) FILTER (WHERE l.kind = 'purchase')                                          AS all_bought_qty,
               SUM(l.taxable_value) FILTER (WHERE l.kind = 'purchase')                                AS all_bought_value
        FROM lines l JOIN products p ON p.id = l.product_id AND p.shop_id = :shop
        GROUP BY p.id, p.name, p.unit
        HAVING COALESCE(SUM(l.qty) FILTER (WHERE l.kind = 'sale' AND l.date >= :start), 0) > 0
        ORDER BY revenue DESC
    """
    out = []
    for r in db.execute(text(sql), {"shop": shop_id, "start": start, "end": end}):
        units, revenue = Decimal(r.units_sold), Decimal(r.revenue)
        avg_sell = (revenue / units).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if units else None
        avg_buy = None
        if r.bought_qty:
            avg_buy = Decimal(r.bought_value) / Decimal(r.bought_qty)
        elif r.all_bought_qty:
            avg_buy = Decimal(r.all_bought_value) / Decimal(r.all_bought_qty)
        gross = None
        margin = None
        if avg_buy is not None:
            avg_buy = avg_buy.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            gross = (revenue - units * avg_buy).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            margin = _pct(avg_sell - avg_buy, avg_sell) if avg_sell else None
        out.append(ProductStat(r.id, r.name, r.unit, units, revenue, avg_sell, avg_buy, margin, gross))
    return out


@dataclass
class Dashboard:
    today: dt.date
    today_figures: Figures
    month: Figures
    previous_month: Figures  # same number of days of last month, for a fair comparison
    six_months: PLReport
    top_products: list[ProductStat]


def dashboard(db: Session, shop_id: uuid.UUID, today: dt.date | None = None) -> Dashboard:
    today = today or today_ist()
    m_start = month_start(today)
    prev_start = add_months(m_start, -1)
    prev_end = min(prev_start + dt.timedelta(days=(today - m_start).days), m_start - dt.timedelta(days=1))
    six = profit_and_loss(db, shop_id, "monthly", today)
    six.buckets = six.buckets[-6:]
    six.start = six.buckets[0].start
    return Dashboard(
        today=today,
        today_figures=totals_between(db, shop_id, today, today),
        month=totals_between(db, shop_id, m_start, today),
        previous_month=totals_between(db, shop_id, prev_start, prev_end),
        six_months=six,
        top_products=product_performance(db, shop_id, m_start, today)[:5],
    )
