"""FY bucketing and P&L aggregation against hand-computed numbers."""

from datetime import date
from decimal import Decimal

import pytest

from app.core.dates import add_months, fy_label, fy_start, week_start
from app.db import new_session
from app.models import Shop
from app.schemas.invoice import InvoiceIn
from app.services import analytics
from app.services.invoices import create_invoice
from tests.test_invoices import gstin

D = Decimal
TODAY = date(2026, 4, 10)  # just after a financial-year boundary


def test_fy_helpers():
    assert fy_start(date(2026, 3, 31)) == date(2025, 4, 1)
    assert fy_start(date(2026, 4, 1)) == date(2026, 4, 1)
    assert fy_start(date(2026, 1, 15)) == date(2025, 4, 1)
    assert fy_label(date(2025, 4, 1)) == "FY 2025-26"
    assert fy_label(date(2099, 4, 1)) == "FY 2099-00"
    assert add_months(date(2026, 1, 31), -2) == date(2025, 11, 1)
    assert add_months(date(2026, 11, 5), 3) == date(2027, 2, 1)
    assert week_start(date(2026, 11, 29)) == date(2026, 11, 23)  # Sunday → Monday


def _inv(db, shop, kind, day, rate, gst="0", party_gstin=None, qty="1", name="Item"):
    data = InvoiceIn.model_validate({
        "kind": kind, "date": day, "party_gstin": party_gstin,
        "lines": [{"name": name, "qty": qty, "rate_before_gst": rate, "gst_percent": gst}],
    })
    return create_invoice(db, shop, None, data)


@pytest.fixture
def books(db):
    """Two shops. Shop A has invoices either side of 1 April 2026; shop B has noise that must never count."""
    a, b = Shop(name="A", state_code="27"), Shop(name="B", state_code="27")
    db.add_all([a, b])
    db.commit()
    with new_session(a.id) as s:
        _inv(s, a, "sale", date(2026, 3, 30), "1000", "18")                       # FY25-26, March
        _inv(s, a, "sale", date(2026, 4, 2), "200", "5", name="Atta", qty="10")  # FY26-27, April
        _inv(s, a, "sale", date(2026, 4, 9), "100", "40", name="Cola", qty="5")
        _inv(s, a, "purchase", date(2026, 4, 1), "120", "5", gstin("27"), name="Atta", qty="10")  # ITC 60
        _inv(s, a, "purchase", date(2026, 4, 3), "30", "18", gstin("24"), name="Cola", qty="10")  # IGST 54 ITC
        _inv(s, a, "expense", date(2026, 4, 5), "1000", "18")            # no GSTIN: 180 GST is a cost, no ITC
        _inv(s, a, "expense", date(2026, 4, 6), "500", "18", gstin("27"))  # ITC 90
        s.commit()
    with new_session(b.id) as s:
        _inv(s, b, "sale", date(2026, 4, 5), "99999", "18")
        _inv(s, b, "purchase", date(2026, 4, 5), "50000", "18", gstin("27"))
        s.commit()
    return a, b


def test_monthly_pl(db, books):
    a, _ = books
    r = analytics.profit_and_loss(db, a.id, "monthly", TODAY)
    assert len(r.buckets) == 12
    assert r.buckets[0].start == date(2025, 5, 1) and r.buckets[-1].start == date(2026, 4, 1)
    assert r.buckets[-1].label == "Apr 2026" and r.buckets[-1].end == TODAY
    april = r.buckets[-1].figures
    assert april.sales == D("2500.00")
    assert april.purchases == D("1500.00")
    assert april.expenses == D("1680.00")  # 1000 + 180 non-claimable GST + 500
    assert april.gross_profit == D("1000.00")
    assert april.net_profit == D("-680.00")
    assert april.margin_pct == D("-27.2")
    assert april.output_gst == D("300.00")  # 100 + 200
    assert april.itc == D("204.00")  # 60 + 54 + 90
    assert april.net_gst_payable == D("96.00")
    march = r.buckets[-2].figures
    assert march.sales == D("1000.00") and march.output_gst == D("180.00")
    assert all(b.figures.sales == 0 for b in r.buckets[:-2])  # empty months are zero-filled
    assert r.totals.sales == D("3500.00")


def test_annual_buckets_follow_indian_fy(db, books):
    a, _ = books
    r = analytics.profit_and_loss(db, a.id, "annual", TODAY)
    assert [b.label for b in r.buckets] == ["FY 2025-26", "FY 2026-27"]
    assert r.buckets[0].figures.sales == D("1000.00")
    assert r.buckets[1].figures.sales == D("2500.00")
    assert r.buckets[0].end == date(2026, 3, 31)


def test_weekly_buckets_start_monday(db, books):
    a, _ = books
    r = analytics.profit_and_loss(db, a.id, "weekly", TODAY)
    assert len(r.buckets) == 12
    assert all(b.start.weekday() == 0 for b in r.buckets)
    by_start = {b.start: b.figures for b in r.buckets}
    assert by_start[date(2026, 3, 30)].sales == D("3000.00")  # 30 Mar + 2 Apr in the same week
    assert by_start[date(2026, 4, 6)].sales == D("500.00")


def test_daily_last_30_days(db, books):
    a, _ = books
    r = analytics.profit_and_loss(db, a.id, "daily", TODAY)
    assert len(r.buckets) == 30 and r.buckets[-1].start == TODAY
    assert r.buckets[0].start == date(2026, 3, 12)
    assert sum((b.figures.sales for b in r.buckets), D(0)) == D("3500.00")


def test_other_shops_rows_never_counted(db, books):
    a, b = books
    assert analytics.profit_and_loss(db, a.id, "monthly", TODAY).totals.sales == D("3500.00")
    assert analytics.profit_and_loss(db, b.id, "monthly", TODAY).totals.sales == D("99999.00")


def test_product_performance(db, books):
    a, _ = books
    stats = {p.name: p for p in analytics.product_performance(db, a.id, date(2026, 4, 1), TODAY)}
    atta = stats["Atta"]
    assert atta.units_sold == D(10) and atta.revenue == D("2000.00")  # 10 × 200
    assert atta.avg_sell == D("200.00") and atta.avg_buy == D("120.00")
    assert atta.margin_pct == D("40.0") and atta.gross_profit == D("800.00")
    cola = stats["Cola"]
    assert cola.avg_sell == D("100.00") and cola.avg_buy == D("30.00")
    assert "Item" not in stats  # nothing of it sold in range


def test_dashboard_compares_same_days_of_last_month(db, books):
    a, _ = books
    d = analytics.dashboard(db, a.id, TODAY)
    assert d.month.sales == D("2500.00")
    assert d.previous_month.sales == D("0.00")  # 1–10 March: nothing
    assert d.today_figures.sales == D("0.00")
    assert len(d.six_months.buckets) == 6 and d.six_months.buckets[-1].label == "Apr 2026"
    assert [p.name for p in d.top_products] == ["Atta", "Cola"]


def test_api_pl_and_export(client):
    from tests.conftest import signup
    from tests.test_invoices import sale

    signup(client)
    client.post("/api/invoices", json=sale())
    for period in ("daily", "weekly", "monthly", "annual"):
        body = client.get("/api/analytics/pl", params={"period": period}).json()
        assert D(body["totals"]["sales"]) == D("570.00"), period
    assert client.get("/api/analytics/pl", params={"period": "hourly"}).status_code == 422

    csv = client.get("/api/analytics/pl/export", params={"period": "monthly", "format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv.headers["content-disposition"]
    lines = csv.text.lstrip("﻿").strip().splitlines()
    assert lines[0].startswith("Period,From,To,Sales (pre-tax)")
    assert lines[-1].startswith("Total,") and "570.00" in lines[-1]
    assert len(lines) == 14  # header + 12 months + total

    xlsx = client.get("/api/analytics/pl/export", params={"period": "monthly", "format": "xlsx"})
    assert xlsx.content[:2] == b"PK"
    import io

    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(xlsx.content)).active
    assert ws["A3"].value == "Period" and ws.cell(ws.max_row, 1).value == "Total"
    assert ws.cell(ws.max_row, 4).value == 570.0

    dash = client.get("/api/dashboard").json()
    assert D(dash["month"]["sales"]) in (D("570.00"), D("0.00"))  # 0 if "2 days ago" was last month
    assert len(dash["latest_invoices"]) == 1 and len(dash["six_months"]["buckets"]) == 6

    prods = client.get("/api/analytics/products").json()
    assert {p["name"] for p in prods["products"]} == {"Aashirvaad Atta 5 kg", "Coca-Cola 750 ml"}
