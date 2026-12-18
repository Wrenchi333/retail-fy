import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.schemas.invoice import InvoiceSummary


class FiguresOut(BaseModel):
    sales: Decimal
    purchases: Decimal
    expenses: Decimal
    gross_profit: Decimal
    net_profit: Decimal
    margin_pct: Decimal | None
    output_gst: Decimal
    itc: Decimal
    net_gst_payable: Decimal
    sale_count: int


class BucketOut(FiguresOut):
    start: dt.date
    end: dt.date
    label: str


class PLOut(BaseModel):
    period: Literal["daily", "weekly", "monthly", "annual"]
    start: dt.date
    end: dt.date
    buckets: list[BucketOut]
    totals: FiguresOut


class ProductStatOut(BaseModel):
    product_id: uuid.UUID
    name: str
    unit: str
    units_sold: Decimal
    revenue: Decimal
    avg_sell: Decimal | None
    avg_buy: Decimal | None
    margin_pct: Decimal | None
    gross_profit: Decimal | None


class ProductsOut(BaseModel):
    start: dt.date
    end: dt.date
    products: list[ProductStatOut]


class DashboardOut(BaseModel):
    today: dt.date
    today_figures: FiguresOut
    month: FiguresOut
    previous_month: FiguresOut
    six_months: PLOut
    top_products: list[ProductStatOut]
    latest_invoices: list[InvoiceSummary]
    unpaid_count: int
    overdue_count: int


class ForecastProductOut(BaseModel):
    product_id: uuid.UUID
    name: str
    unit: str
    daily: list[float]
    next_7: float
    last_7: float


class ForecastAccuracyOut(BaseModel):
    holdout_days: int
    wape_model: float
    wape_last_week: float
    wape_average: float
    average_days: int


class ForecastOut(BaseModel):
    today: dt.date
    days: list[dt.date]
    history_start: dt.date | None
    accuracy: ForecastAccuracyOut | None
    products: list[ForecastProductOut]
    message: str | None
