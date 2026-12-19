"""Stock in hand per product, worked out from the bills already saved, plus manual adjustments.

stock = units on purchase bills − units on sale bills + stock adjustments (opening stock, damage, loss, counts).
Days left = stock ÷ the forecast's expected daily sales for the next week (app/services/forecast.py).
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.dates import today_ist
from app.services.forecast import HORIZON, sales_forecast

LOW_DAYS = 7  # "running low" = expected to sell out within a week

SQL = """
    WITH moves AS (
        SELECT ii.product_id,
               SUM(ii.qty) FILTER (WHERE i.kind = 'purchase')            AS bought,
               SUM(ii.qty) FILTER (WHERE i.kind = 'sale')                AS sold,
               SUM(ii.taxable_value) FILTER (WHERE i.kind = 'purchase')  AS bought_value,
               MAX(i.date) FILTER (WHERE i.kind = 'sale')                AS last_sold
        FROM invoice_items ii JOIN invoices i ON i.id = ii.invoice_id
        WHERE ii.shop_id = :shop AND i.shop_id = :shop AND ii.product_id IS NOT NULL AND i.date <= :today
        GROUP BY ii.product_id
    ), adj AS (
        SELECT product_id, SUM(qty) AS qty FROM stock_adjustments
        WHERE shop_id = :shop AND date <= :today GROUP BY product_id
    )
    SELECT p.id, p.name, p.unit, m.bought, m.bought_value, m.last_sold,
           COALESCE(m.bought, 0) - COALESCE(m.sold, 0) + COALESCE(a.qty, 0) AS in_stock
    FROM products p
    LEFT JOIN moves m ON m.product_id = p.id
    LEFT JOIN adj a ON a.product_id = p.id
    WHERE p.shop_id = :shop
"""


@dataclass
class StockLine:
    product_id: uuid.UUID
    name: str
    unit: str
    in_stock: Decimal
    avg_cost: Decimal | None  # average purchase price before GST
    stock_value: Decimal | None  # in_stock × avg_cost (0 when out of stock)
    last_sold: dt.date | None
    expected_daily: float | None  # forecast units per day over the next week
    days_left: float | None
    status: str  # "out", "low" or "ok"


@dataclass
class Inventory:
    today: dt.date
    items: list[StockLine]
    stock_value: Decimal
    forecast_message: str | None  # why there is no "days left" (forecast unavailable)


def _status(in_stock: Decimal, days_left: float | None) -> str:
    if in_stock <= 0:
        return "out"
    return "low" if days_left is not None and days_left < LOW_DAYS else "ok"


def stock_levels(db: Session, shop_id: uuid.UUID, today: dt.date | None = None) -> Inventory:
    today = today or today_ist()
    forecast = sales_forecast(db, shop_id, today)
    daily = {f.product_id: f.next_7 / HORIZON for f in forecast.products}
    items = []
    for r in db.execute(text(SQL), {"shop": shop_id, "today": today}):
        in_stock = Decimal(r.in_stock).normalize() + 0  # + 0 turns -0 into 0
        avg_cost = (Decimal(r.bought_value) / Decimal(r.bought)).quantize(Decimal("0.01"), ROUND_HALF_UP) if r.bought else None
        value = None if avg_cost is None else (max(in_stock, Decimal(0)) * avg_cost).quantize(Decimal("0.01"), ROUND_HALF_UP)
        rate = daily.get(r.id)
        days_left = round(max(float(in_stock), 0) / rate, 1) if rate else None
        items.append(StockLine(r.id, r.name, r.unit, in_stock, avg_cost, value, r.last_sold,
                               None if rate is None else round(rate, 2), days_left, _status(in_stock, days_left)))
    order = {"out": 0, "low": 1, "ok": 2}
    items.sort(key=lambda s: (order[s.status], s.days_left if s.days_left is not None else float("inf"), s.name.lower()))
    total = sum((s.stock_value or Decimal(0) for s in items), Decimal(0))
    return Inventory(today, items, total, forecast.message)
