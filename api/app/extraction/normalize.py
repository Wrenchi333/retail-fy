"""Check and clean the model's output into an editable draft + human-readable warnings.

Nothing here is saved: the draft goes to the review screen, and the user confirms it.
"""

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from difflib import SequenceMatcher

from app.core.dates import GST_START, today_ist
from app.core.india import STATES, gstin_problem, normalise_gstin
from app.extraction.schema import ExtractedInvoice
from app.llm.base import ShopContext
from app.schemas.invoice import EXPENSE_CATEGORIES
from app.services.gst_math import (
    GST_SLABS,
    compute_invoice,
    compute_line,
    money,
    supply_type_for,
    total_mismatch,
)

OLD_SLABS = (Decimal(12), Decimal(28))
Q3 = Decimal("0.001")


@dataclass
class NormalizedDraft:
    draft: dict
    warnings: list[str] = field(default_factory=list)
    computed_total: Decimal = Decimal(0)
    printed_total: Decimal | None = None
    mismatch: bool = False

    def as_result(self) -> dict:
        return {
            "draft": self.draft,
            "warnings": self.warnings,
            "computed_total": str(self.computed_total),
            "printed_total": None if self.printed_total is None else str(self.printed_total),
            "mismatch": self.mismatch,
        }


def _dec(v) -> Decimal | None:
    if v is None:
        return None
    try:
        d = Decimal(str(v).replace(",", "").replace("₹", "").strip())
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _plain(d: Decimal) -> str:
    """Decimal → string without exponent or trailing zeros ('2', '133.5')."""
    s = format(d, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _similar(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    norm = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()  # noqa: E731
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def _parse_date(raw: str | None) -> dt.date | None:
    if not raw:
        return None
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _clean_gstin(raw: str | None, who: str, warnings: list[str]) -> str | None:
    g = normalise_gstin(raw)
    if not g:
        return None
    if problem := gstin_problem(g):
        warnings.append(f"{who} GSTIN '{g}' looks wrong ({problem}). It was left out — please check the bill.")
        return None
    return g


def normalize(ex: ExtractedInvoice, shop: ShopContext, today: dt.date | None = None) -> NormalizedDraft:
    today = today or today_ist()
    w: list[str] = []

    seller_gstin = _clean_gstin(ex.seller_gstin, "Seller", w)
    buyer_gstin = _clean_gstin(ex.buyer_gstin, "Buyer", w)
    party_gstin_raw = normalise_gstin(ex.party_gstin)

    # ---- sale or purchase? Decide from the shop's own GSTIN / name, not just the model's guess. --------------
    shop_names = [n for n in (shop.name, shop.legal_name) if n]
    shop_is_seller = bool(shop.gstin and seller_gstin == shop.gstin) or max((_similar(ex.seller_name, n) for n in shop_names), default=0) >= 0.85
    shop_is_buyer = bool(shop.gstin and buyer_gstin == shop.gstin) or max((_similar(ex.buyer_name, n) for n in shop_names), default=0) >= 0.85
    kind = ex.kind
    if shop_is_seller and not shop_is_buyer:
        kind = "sale"
    elif shop_is_buyer and not shop_is_seller:
        kind = "expense" if ex.kind == "expense" else "purchase"
    elif not (shop_is_seller or shop_is_buyer) and (seller_gstin or buyer_gstin):
        w.append("Your shop's name/GSTIN isn't on this bill, so the type (sale/purchase/expense) is a guess — please check it.")

    if kind == "sale":
        party_name = ex.buyer_name or (ex.party_name if not shop_is_seller else None)
        party_gstin = buyer_gstin or (party_gstin_raw if party_gstin_raw != shop.gstin else None)
    else:
        party_name = ex.seller_name or ex.party_name
        party_gstin = seller_gstin or (party_gstin_raw if party_gstin_raw != shop.gstin else None)
    if party_gstin and gstin_problem(party_gstin):
        party_gstin = None
    party_state = party_gstin[:2] if party_gstin and party_gstin[:2] in STATES else None

    # ---- supply type ------------------------------------------------------------------------------------------
    if party_state:
        supply = supply_type_for(shop.state_code, party_state)
        if ex.supply_type and ex.supply_type != supply:
            w.append(
                f"The bill shows {'IGST' if ex.supply_type == 'inter' else 'CGST+SGST'}, but the GSTINs say "
                f"{'another state' if supply == 'inter' else 'the same state'}. Using {'IGST' if supply == 'inter' else 'CGST+SGST'} — please check."
            )
    else:
        supply = ex.supply_type or "intra"

    # ---- date ---------------------------------------------------------------------------------------------------
    date = _parse_date(ex.date)
    if date is None:
        w.append("Couldn't read the invoice date — set to today. Please correct it.")
        date = today
    elif date > today:
        w.append(f"The date read was {date:%d %b %Y}, which is in the future — set to today. Please check.")
        date = today
    elif date < GST_START:
        w.append(f"The date read was {date:%d %b %Y}, before GST began — set to today. Please check.")
        date = today
    elif (today - date).days > 400:
        w.append(f"This bill is dated {date:%d %b %Y}, more than a year ago — is that right?")

    # ---- lines --------------------------------------------------------------------------------------------------
    lines = []
    for i, li in enumerate(ex.line_items, start=1):
        name = (li.name or "").strip()
        rate = _dec(li.rate_before_gst)
        amount = _dec(li.amount)
        if not name and rate is None and amount is None:
            continue
        qty = _dec(li.qty)
        if qty is None or qty <= 0:
            # Single charges (rent, "Energy charges") have no quantity: 1. If both rate and amount are
            # printed, the quantity follows from them. The total cross-check catches anything odd.
            if rate and rate > 0 and amount and amount > 0:
                qty = amount / rate
            else:
                qty = Decimal(1)
        qty = qty.quantize(Q3, rounding=ROUND_HALF_UP)
        if rate is None or rate < 0:
            if amount is not None and amount >= 0:
                rate = amount / qty
            else:
                rate = Decimal(0)
                w.append(f"Line {i}: rate missing — please enter it.")
        gst = _dec(li.gst_percent)
        if gst is None:
            gst = Decimal(0)
            if kind != "expense":
                w.append(f"Line {i} ({name or 'item'}): GST rate not shown — set to 0%. Check the rate table.")
        elif gst < 0 or gst > 40:
            w.append(f"Line {i}: GST {gst}% is not possible — set to 0%. Please check.")
            gst = Decimal(0)
        elif gst not in GST_SLABS and gst not in OLD_SLABS:
            w.append(f"Line {i}: GST {gst}% is not a standard slab — please check.")
        elif gst in OLD_SLABS and date >= dt.date(2025, 9, 22):
            w.append(f"Line {i}: {gst}% is a pre-GST-2.0 rate but the bill is dated after 22 Sep 2025 — please check.")
        hsn = re.sub(r"\D", "", li.hsn or "")[:8] or None
        lines.append({
            "name": (name or f"Item {i}")[:200],
            "hsn": hsn,
            "qty": qty,
            "unit": (li.unit or "pcs").strip().lower()[:16] or "pcs",
            "rate": money(rate),
            "gst": gst.quantize(Decimal("0.01")),
        })

    if not lines:
        w.append("No items could be read. Add them by hand.")

    def totals(ls):
        return compute_invoice([compute_line(l["qty"], l["rate"], l["gst"], supply) for l in ls])

    t = totals(lines)
    printed = _dec(ex.printed_total)
    printed = money(printed) if printed is not None and printed >= 0 else None

    # Rates that already include GST show up as: taxable ≈ printed total while tax > 0.
    if printed and t.tax_total > 0 and total_mismatch(printed, t.grand_total) and not total_mismatch(printed, t.taxable_value):
        for l in lines:
            l["rate"] = money(l["rate"] * 100 / (100 + l["gst"]))
        t = totals(lines)
        w.append("The prices looked GST-inclusive, so they were converted to before-GST rates. Please check.")

    round_off = Decimal(0)
    if printed is not None:
        diff = printed - t.grand_total
        if diff != 0 and abs(diff) <= 1:
            round_off = diff  # bills round to the rupee
    grand = t.grand_total + round_off
    mismatch = total_mismatch(printed, grand)
    if mismatch:
        w.append(
            f"Printed total ₹{printed:,.2f} differs from the computed ₹{grand:,.2f} by more than 1%. "
            "Check quantities, rates and GST before saving."
        )
    elif printed is not None and abs(printed - grand) > 1:
        w.append(
            f"Printed total ₹{printed:,.2f} is ₹{abs(printed - grand):,.2f} away from the computed ₹{grand:,.2f} "
            "(under 1% — often a discount or rounding). Check if it matters."
        )
    elif printed is None and lines:
        w.append("No printed total found to cross-check against.")

    category = None
    if kind == "expense":
        cat = (ex.expense_category or "").strip().lower()
        category = next((c for c in EXPENSE_CATEGORIES if c.lower() == cat), "Other")

    draft = {
        "kind": kind,
        "invoice_number": (ex.invoice_number or "").strip()[:64] or None,
        "date": date.isoformat(),
        "party_name": (party_name or "").strip()[:200] or None,
        "party_gstin": party_gstin,
        "party_state_code": party_state,
        "supply_type": supply,
        "expense_category": category,
        "payment_status": "paid",
        "due_date": None,
        "notes": (ex.notes or "").strip()[:2000] or None,
        "printed_total": None if printed is None else str(printed),
        "round_off": str(money(round_off)),
        "lines": [
            {
                "name": l["name"],
                "hsn": l["hsn"],
                "qty": _plain(l["qty"]),
                "unit": l["unit"],
                "rate_before_gst": str(l["rate"]),
                "gst_percent": _plain(l["gst"]),
            }
            for l in lines
        ],
    }
    return NormalizedDraft(draft=draft, warnings=w, computed_total=grand, printed_total=printed, mismatch=mismatch)


def manual_draft(today: dt.date | None = None) -> dict:
    """Blank draft for when AI reading is unavailable."""
    return {
        "kind": "purchase", "invoice_number": None, "date": (today or today_ist()).isoformat(), "party_name": None,
        "party_gstin": None, "party_state_code": None, "supply_type": "intra", "expense_category": None,
        "payment_status": "paid", "due_date": None, "notes": None, "printed_total": None, "round_off": "0.00", "lines": [],
    }
