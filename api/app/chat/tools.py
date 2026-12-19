"""Functions the assistant can call. Every call runs on a DB session scoped to the signed-in shop.

Results are small JSON objects with rupee amounts as numbers (before GST unless named *_gst).
Arguments come from the model, so each one is validated and bad values produce {"error": ...}.
"""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.dates import add_months, month_start, today_ist
from app.knowledge import search as knowledge
from app.llm import get_provider
from app.llm.base import ToolSpec
from app.models import GstRate, Invoice
from app.services import analytics
from app.services.gst_rates import latest_as_of, search_rates
from app.services.inventory import LOW_DAYS
from app.services.inventory import stock_levels as _stock_levels
from app.services.invoices import list_invoices

PERIODS = ("daily", "weekly", "monthly", "annual")


def _n(v: Decimal | None) -> float | None:
    return None if v is None else float(v)


def _month(arg: Any, today: dt.date) -> tuple[dt.date, dt.date, str]:
    """'2026-11' / '' → (first day, last day capped at today, label)."""
    if not arg:
        start = month_start(today)
    else:
        try:
            y, m = str(arg).strip()[:7].split("-")
            start = dt.date(int(y), int(m), 1)
        except (ValueError, TypeError):
            raise ValueError("month must look like 2026-11") from None
    end = min(add_months(start, 1) - dt.timedelta(days=1), today)
    if start > today:
        raise ValueError("that month hasn't started yet")
    return start, end, f"{start:%B %Y}"


def _date(arg: Any, name: str) -> dt.date | None:
    if not arg:
        return None
    try:
        return dt.date.fromisoformat(str(arg)[:10])
    except ValueError:
        raise ValueError(f"{name} must be a date like 2026-11-01") from None


def _figures(f: analytics.Figures) -> dict:
    return {
        "sales": _n(f.sales),
        "purchases": _n(f.purchases),
        "expenses": _n(f.expenses),
        "gross_profit": _n(f.gross_profit),
        "net_profit": _n(f.net_profit),
        "margin_pct": _n(f.margin_pct),
        "output_gst": _n(f.output_gst),
        "input_tax_credit": _n(f.itc),
        "net_gst_payable": _n(f.net_gst_payable),
        "bills": f.sale_count,
    }


def _product(p: analytics.ProductStat) -> dict:
    return {
        "product": p.name,
        "units_sold": _n(p.units_sold),
        "unit": p.unit,
        "revenue": _n(p.revenue),
        "avg_sell_price": _n(p.avg_sell),
        "avg_buy_price": _n(p.avg_buy),
        "margin_pct": _n(p.margin_pct),
        "est_gross_profit": _n(p.gross_profit),
    }


# ---- tools -------------------------------------------------------------------------------------------------------

def get_pl(db: Session, shop_id: uuid.UUID, today: dt.date, period: str = "monthly") -> dict:
    if period not in PERIODS:
        raise ValueError(f"period must be one of {', '.join(PERIODS)}")
    r = analytics.profit_and_loss(db, shop_id, period, today)  # type: ignore[arg-type]
    return {
        "period": period,
        "from": r.start.isoformat(),
        "to": r.end.isoformat(),
        "buckets": [{"label": b.label, **_figures(b.figures)} for b in r.buckets],
        "totals": _figures(r.totals),
        "note": "Rupees before GST. Profit = sales − purchases − expenses (no stock adjustment).",
    }


def top_products(db: Session, shop_id: uuid.UUID, today: dt.date, month: str | None = None, limit: int = 10, sort_by: str = "revenue") -> dict:
    start, end, label = _month(month, today)
    keys = {"revenue": "revenue", "profit": "gross_profit", "units": "units_sold"}
    if sort_by not in keys:
        raise ValueError("sort_by must be revenue, profit or units")
    stats = analytics.product_performance(db, shop_id, start, end)
    key = keys[sort_by]
    stats.sort(key=lambda p: getattr(p, key) if getattr(p, key) is not None else Decimal("-1e18"), reverse=True)
    limit = max(1, min(int(limit or 10), 25))
    return {"month": label, "sorted_by": sort_by, "products": [_product(p) for p in stats[:limit]], "products_sold": len(stats)}


def product_margins(db: Session, shop_id: uuid.UUID, today: dt.date, from_date: str | None = None, to_date: str | None = None) -> dict:
    end = _date(to_date, "to_date") or today
    start = _date(from_date, "from_date") or end - dt.timedelta(days=89)
    if start > end:
        raise ValueError("from_date is after to_date")
    stats = analytics.product_performance(db, shop_id, start, end)
    with_margin = [p for p in stats if p.margin_pct is not None]
    by_margin = sorted(with_margin, key=lambda p: p.margin_pct)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "products": [_product(p) for p in stats[:30]],
        "lowest_margin": [_product(p) for p in by_margin[:5]],
        "highest_margin": [_product(p) for p in by_margin[::-1][:5]],
        "note": "Average prices before GST; buy price falls back to earlier purchases when none fall in the range.",
    }


def find_invoices(
    db: Session,
    shop_id: uuid.UUID,
    today: dt.date,
    kind: str | None = None,
    party: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    payment: str | None = None,
    limit: int = 15,
) -> dict:
    if kind and kind not in ("sale", "purchase", "expense"):
        raise ValueError("kind must be sale, purchase or expense")
    if payment and payment not in ("paid", "unpaid", "overdue"):
        raise ValueError("payment must be paid, unpaid or overdue")
    page = list_invoices(
        db,
        kind=kind,
        q=(party or "").strip()[:100] or None,
        date_from=_date(from_date, "from_date"),
        date_to=_date(to_date, "to_date"),
        payment_status="unpaid" if payment in ("unpaid", "overdue") else payment,
        overdue=payment == "overdue",
        page_size=max(1, min(int(limit or 15), 30)),
    )
    return {
        "matching_invoices": page.total,
        "total_amount_incl_gst": _n(page.total_amount),
        "shown": len(page.items),
        "invoices": [
            {
                "date": i.date.isoformat(),
                "kind": i.kind,
                "number": i.invoice_number,
                "party": i.party_name or i.expense_category,
                "total_incl_gst": _n(i.grand_total),
                "gst": _n(i.tax_total),
                "payment": "overdue" if i.overdue else i.payment_status,
                "due_date": i.due_date.isoformat() if i.due_date else None,
            }
            for i in page.items
        ],
    }


def gst_rate_lookup(db: Session, shop_id: uuid.UUID, today: dt.date, query: str = "") -> dict:
    query = (query or "").strip()[:100]
    if not query:
        raise ValueError("query is required (item name, Hindi name or HSN)")
    rows: list[GstRate] = search_rates(db, q=query, limit=8)
    if not rows:  # retry word by word (the table is small; partial matches help)
        for word in sorted(query.split(), key=len, reverse=True):
            rows = search_rates(db, q=word, limit=8)
            if rows:
                break
    as_of = latest_as_of(db)
    return {
        "as_of": as_of.isoformat() if as_of else None,
        "matches": [
            {"item": r.item, "category": r.category, "hsn": r.hsn, "rate_pct": _n(r.rate),
             "earlier_rate_pct": _n(r.previous_rate), "note": r.note}
            for r in rows
        ],
        "note": "Reference table of common retail items. Exact rate depends on HSN and description — confirm on the CBIC site.",
    }


def search_gst_documents(db: Session, shop_id: uuid.UUID, today: dt.date, query: str = "") -> dict:
    """Retrieval step of the RAG pipeline: the passages of the official GST documents that best match the question."""
    query = (query or "").strip()[:300]
    if not query:
        raise ValueError("query is required (the GST question, in English)")
    hits = knowledge.search(db, query, get_provider(), limit=5)
    if not hits:
        return {"passages": [], "note": "Nothing about this in the official GST documents loaded in the app."}
    return {
        "passages": [
            {"source": f"{h.title}, {h.publisher}, {h.published:%d %b %Y}, page {h.page}", "published": h.published.isoformat(), "url": h.url, "text": h.text}
            for h in hits
        ],
        "note": "Use only facts these passages state, citing each one's source. If they don't state the answer, say the "
        "official documents in the app don't cover it, then give any general guidance under the words 'General guidance "
        "(not from the documents):'. If sources disagree, the newest one applies.",
    }


def gst_due_summary(db: Session, shop_id: uuid.UUID, today: dt.date, month: str | None = None) -> dict:
    start, end, label = _month(month, today)
    f = analytics.totals_between(db, shop_id, start, end)
    split = db.execute(
        select(
            Invoice.kind,
            func.coalesce(func.sum(Invoice.cgst), 0),
            func.coalesce(func.sum(Invoice.sgst), 0),
            func.coalesce(func.sum(Invoice.igst), 0),
            func.count(),
            func.count(case((Invoice.party_gstin.is_not(None), 1))),
        )
        .where(Invoice.shop_id == shop_id, Invoice.date.between(start, end))
        .group_by(Invoice.kind)
    ).all()
    by_kind = {k: {"cgst": _n(c), "sgst": _n(s), "igst": _n(i), "invoices": n, "with_party_gstin": g} for k, c, s, i, n, g in split}
    nxt = add_months(start, 1)
    sales = by_kind.get("sale", {})
    return {
        "month": label,
        "output_gst": _n(f.output_gst),
        "input_tax_credit": _n(f.itc),
        "net_gst_payable": _n(f.net_gst_payable),
        "credit_carried_forward": _n(-f.net_gst_payable) if f.net_gst_payable < 0 else 0.0,
        "sales_tax_split": {k: sales.get(k) for k in ("cgst", "sgst", "igst")},
        "b2b_sales_invoices": sales.get("with_party_gstin", 0),
        "b2c_sales_invoices": (sales.get("invoices", 0) or 0) - (sales.get("with_party_gstin", 0) or 0),
        "by_kind": by_kind,
        "usual_due_dates_monthly_filers": {"GSTR-1": nxt.replace(day=11).isoformat(), "GSTR-3B": nxt.replace(day=20).isoformat()},
        "note": (
            "Estimate from saved bills only. Due dates shown are the usual ones for monthly filers; QRMP (quarterly) "
            "filers and any government extensions differ — check the GST portal or a CA before filing."
        ),
    }


def stock_levels(db: Session, shop_id: uuid.UUID, today: dt.date, only_low: bool = False, limit: int = 25) -> dict:
    if not isinstance(only_low, bool):
        raise ValueError("only_low must be true or false")
    limit = max(1, min(int(limit), 50))
    inv = _stock_levels(db, shop_id, today)
    items = [s for s in inv.items if s.status != "ok"] if only_low else inv.items
    return {
        "as_of": inv.today.isoformat(),
        "stock_value_at_cost": _n(inv.stock_value),
        "out_of_stock": sum(s.status == "out" for s in inv.items),
        "running_low": sum(s.status == "low" for s in inv.items),
        "products": [
            {
                "name": s.name, "unit": s.unit, "in_stock": _n(s.in_stock), "status": s.status,
                "days_left": s.days_left, "expected_daily_sales": s.expected_daily,
                "avg_cost": _n(s.avg_cost), "stock_value": _n(s.stock_value),
                "last_sold": s.last_sold.isoformat() if s.last_sold else None,
            }
            for s in items[:limit]
        ],
        "note": (
            "Stock = units bought - units sold on saved bills + manual adjustments (opening stock, damage, counts). "
            f"'low' = expected to sell out within {LOW_DAYS} days by the sales forecast. Sorted most urgent first."
            + (f" Forecast unavailable: {inv.forecast_message}" if inv.forecast_message else "")
        ),
    }


# ---- registry ----------------------------------------------------------------------------------------------------

_DATE = {"type": "string", "description": "Date as YYYY-MM-DD"}
_MONTH = {"type": "string", "description": "Month as YYYY-MM; omit for the current month"}

TOOLS: list[ToolSpec] = [
    ToolSpec(
        "get_pl",
        "Profit & loss for this shop: sales, purchases, expenses, gross and net profit, margin and GST per period. "
        "daily = last 30 days, weekly = last 12 weeks, monthly = last 12 months, annual = Indian financial years (Apr–Mar).",
        {"type": "object", "properties": {"period": {"type": "string", "enum": list(PERIODS)}}, "required": ["period"]},
    ),
    ToolSpec(
        "top_products",
        "Best-selling products of this shop for one month with units, revenue, average buy/sell price and margin.",
        {
            "type": "object",
            "properties": {
                "month": _MONTH,
                "limit": {"type": "integer", "description": "How many products (1-25), default 10"},
                "sort_by": {"type": "string", "enum": ["revenue", "profit", "units"]},
            },
        },
    ),
    ToolSpec(
        "product_margins",
        "Margin of every product the shop sold in a date range (default last 90 days), with the lowest and highest margins.",
        {"type": "object", "properties": {"from_date": _DATE, "to_date": _DATE}},
    ),
    ToolSpec(
        "find_invoices",
        "Search this shop's saved invoices by type, party name, dates and payment status. Returns matches and totals.",
        {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["sale", "purchase", "expense"]},
                "party": {"type": "string", "description": "Customer/supplier name, bill number or expense category"},
                "from_date": _DATE,
                "to_date": _DATE,
                "payment": {"type": "string", "enum": ["paid", "unpaid", "overdue"]},
                "limit": {"type": "integer", "description": "Max invoices to list (1-30)"},
            },
        },
    ),
    ToolSpec(
        "gst_rate_lookup",
        "Look up the current GST 2.0 rate and earlier rate of a goods or services item from the reference table "
        "(item name in English or Hindi, brand, or HSN code).",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    ),
    ToolSpec(
        "gst_due_summary",
        "GST position of this shop for a month: output GST, input tax credit, net payable or credit, CGST/SGST/IGST split, "
        "B2B vs B2C sales count and the usual GSTR-1 / GSTR-3B due dates.",
        {"type": "object", "properties": {"month": _MONTH}},
    ),
    ToolSpec(
        "search_gst_documents",
        "Search official GST documents (GST Council and CBIC: 57th Council recommendations and FAQs from Oct 2026, "
        "GST 2.0 rate changes and FAQs from Sep 2025, CBIC 'GST Concept & Status' from Apr 2019) for rules, rates, schemes, returns, deadlines and definitions. Returns passages "
        "with their source, date and page. Write the query in English.",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    ),
    ToolSpec(
        "stock_levels",
        "Stock in hand for this shop's products (bought minus sold on saved bills, plus manual adjustments), its value at "
        "cost, days of stock left by the sales forecast, and which products are out of stock or running low.",
        {
            "type": "object",
            "properties": {
                "only_low": {"type": "boolean", "description": "Only products out of stock or running low"},
                "limit": {"type": "integer", "description": "Max products to list (1-50), default 25"},
            },
        },
    ),
]

_FUNCS = {
    "get_pl": get_pl,
    "top_products": top_products,
    "product_margins": product_margins,
    "find_invoices": find_invoices,
    "gst_rate_lookup": gst_rate_lookup,
    "gst_due_summary": gst_due_summary,
    "search_gst_documents": search_gst_documents,
    "stock_levels": stock_levels,
}
_ALLOWED_ARGS = {t.name: set(t.parameters.get("properties", {})) for t in TOOLS}

LABELS = {
    "get_pl": "Checking your profit & loss",
    "top_products": "Looking at your top products",
    "product_margins": "Working out product margins",
    "find_invoices": "Searching your invoices",
    "gst_rate_lookup": "Looking up the GST rate",
    "gst_due_summary": "Adding up your GST",
    "search_gst_documents": "Searching official GST documents",
    "stock_levels": "Checking your stock",
}


def execute(db: Session, shop_id: uuid.UUID, name: str, args: dict[str, Any], today: dt.date | None = None) -> dict:
    """Run one tool for one shop. Unknown tools/arguments and bad values come back as {"error": ...}."""
    fn = _FUNCS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}
    clean = {k: v for k, v in (args or {}).items() if k in _ALLOWED_ARGS[name]}
    try:
        return fn(db, shop_id, today or today_ist(), **clean)
    except (ValueError, TypeError) as e:
        return {"error": str(e)}
