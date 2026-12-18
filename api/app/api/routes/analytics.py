import csv
import datetime as dt
import io
from dataclasses import asdict
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select

from app.api.deps import CurrentCtx
from app.core.dates import today_ist
from app.models import Invoice
from app.schemas.analytics import BucketOut, DashboardOut, FiguresOut, ForecastOut, PLOut, ProductsOut, ProductStatOut
from app.schemas.invoice import InvoiceSummary
from app.services import analytics as svc
from app.services.forecast import sales_forecast
from app.services.invoices import is_overdue

router = APIRouter(prefix="/api", tags=["analytics"])

PeriodQ = Annotated[Literal["daily", "weekly", "monthly", "annual"], Query()]


def _pl_out(report: svc.PLReport) -> PLOut:
    return PLOut(
        period=report.period,
        start=report.start,
        end=report.end,
        buckets=[BucketOut(start=b.start, end=b.end, label=b.label, **b.figures.as_dict()) for b in report.buckets],
        totals=FiguresOut(**report.totals.as_dict()),
    )


def _product_out(p: svc.ProductStat) -> ProductStatOut:
    return ProductStatOut(**asdict(p))


@router.get("/analytics/pl", response_model=PLOut)
def profit_and_loss(ctx: CurrentCtx, period: PeriodQ = "monthly") -> PLOut:
    return _pl_out(svc.profit_and_loss(ctx.db, ctx.shop_id, period))


@router.get("/analytics/products", response_model=ProductsOut)
def products(
    ctx: CurrentCtx,
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
) -> ProductsOut:
    end = date_to or today_ist()
    start = date_from or end - dt.timedelta(days=89)
    if start > end:
        raise HTTPException(422, "'from' must be on or before 'to'")
    stats = svc.product_performance(ctx.db, ctx.shop_id, start, end)
    return ProductsOut(start=start, end=end, products=[_product_out(p) for p in stats])


@router.get("/analytics/forecast", response_model=ForecastOut)
def forecast(ctx: CurrentCtx) -> ForecastOut:
    """Expected units per product for the next 7 days, with the model's error on recent weeks (up to 28 days)."""
    return ForecastOut.model_validate(asdict(sales_forecast(ctx.db, ctx.shop_id)))


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(ctx: CurrentCtx) -> DashboardOut:
    d = svc.dashboard(ctx.db, ctx.shop_id)
    latest = ctx.db.scalars(select(Invoice).order_by(Invoice.date.desc(), Invoice.created_at.desc()).limit(6)).all()
    summaries = []
    for inv in latest:
        s = InvoiceSummary.model_validate(inv)
        s.overdue = is_overdue(inv, d.today)
        summaries.append(s)
    unpaid = ctx.db.scalar(select(func.count()).select_from(Invoice).where(Invoice.payment_status == "unpaid"))
    overdue = ctx.db.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.payment_status == "unpaid", Invoice.due_date < d.today)
    )
    return DashboardOut(
        today=d.today,
        today_figures=FiguresOut(**d.today_figures.as_dict()),
        month=FiguresOut(**d.month.as_dict()),
        previous_month=FiguresOut(**d.previous_month.as_dict()),
        six_months=_pl_out(d.six_months),
        top_products=[_product_out(p) for p in d.top_products],
        latest_invoices=summaries,
        unpaid_count=unpaid or 0,
        overdue_count=overdue or 0,
    )


# ---- Export -------------------------------------------------------------------------------------------------

COLUMNS = [
    ("Period", "label"),
    ("From", "start"),
    ("To", "end"),
    ("Sales (pre-tax)", "sales"),
    ("Purchases", "purchases"),
    ("Expenses", "expenses"),
    ("Gross profit", "gross_profit"),
    ("Net profit", "net_profit"),
    ("Margin %", "margin_pct"),
    ("Output GST", "output_gst"),
    ("Input tax credit", "itc"),
    ("Net GST payable", "net_gst_payable"),
]


def _rows(report: svc.PLReport) -> list[list]:
    rows = [[b.label, b.start, b.end, *[b.figures.as_dict()[k] for _, k in COLUMNS[3:]]] for b in report.buckets]
    t = report.totals.as_dict()
    rows.append(["Total", report.start, report.end, *[t[k] for _, k in COLUMNS[3:]]])
    return rows


@router.get("/analytics/pl/export")
def export_pl(ctx: CurrentCtx, period: PeriodQ = "monthly", format: Literal["csv", "xlsx"] = "csv") -> Response:
    report = svc.profit_and_loss(ctx.db, ctx.shop_id, period)
    rows = _rows(report)
    stem = f"profit-loss-{period}-{report.end.isoformat()}"

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([c for c, _ in COLUMNS])
        for r in rows:
            writer.writerow(["" if v is None else v for v in r])
        # BOM so Excel opens UTF-8 correctly
        return Response(
            "﻿" + buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}.csv"'},
        )

    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Profit & loss"
    ws.append([f"{ctx.shop.name} — profit & loss ({period})"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append([c for c, _ in COLUMNS])
    for cell in ws[3]:
        cell.font = Font(bold=True)
    for r in rows:
        ws.append([float(v) if isinstance(v, Decimal) else v for v in r])
    last = ws.max_row
    for cell in ws[last]:
        cell.font = Font(bold=True)
    for row in ws.iter_rows(min_row=4, max_row=last):
        for cell in row[1:3]:
            cell.number_format = "dd-mmm-yyyy"
        for cell in row[3:]:
            cell.number_format = "#,##,##0.00" if cell.column != 9 else "0.0"
    for col, width in zip("ABCDEFGHIJKL", [16, 12, 12, 16, 14, 14, 14, 14, 10, 14, 16, 16], strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "B4"
    out = io.BytesIO()
    wb.save(out)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{stem}.xlsx"'},
    )
