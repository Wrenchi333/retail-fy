"""Demo data: ~5 months of a Pune kirana store (sales, purchases from 3 suppliers, monthly expenses, opening stock).

    python -m app.seed.demo            # create the demo shop if it does not exist
    python -m app.seed.demo --reset    # delete and recreate it

Sign in with DEMO_EMAIL / DEMO_PASSWORD below (local demo account, not a real credential).
Deterministic: the same date range always gives the same data.
"""

import argparse
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.dates import FESTIVALS as CORE_FESTIVALS
from app.core.dates import IST
from app.core.india import gstin_check_char
from app.core.security import hash_password
from app.db import new_session
from app.models import Invoice, InvoiceItem, Product, Shop, StockAdjustment, User
from app.services.gst_math import compute_invoice, compute_line, money, rupee_round_off
from app.services.products import name_key

DEMO_EMAIL = "demo@retailfy.test"
DEMO_PASSWORD = "demo-kirana-2026"
SHOP_STATE = "27"  # Maharashtra


def make_gstin(state: str, pan: str, entity: str = "1") -> str:
    first14 = f"{state}{pan}{entity}Z"
    return first14 + gstin_check_char(first14)


@dataclass(frozen=True)
class Item:
    name: str
    hsn: str
    gst: Decimal
    unit: str
    buy: Decimal  # per unit, before GST, after distributor trade discount
    sell: Decimal  # per unit, before GST
    demand: float  # average units sold per day
    supplier: str  # key into SUPPLIERS


D = Decimal
# GST 2.0 rates (from 22 Sep 2025). Prices are before GST.
CATALOG: list[Item] = [
    Item("Aashirvaad Atta 5 kg", "1101", D(5), "pcs", D("214.50"), D("252.00"), 4.0, "pune"),
    Item("India Gate Basmati Rice 1 kg", "1006", D(5), "pcs", D("111.00"), D("134.00"), 3.0, "pune"),
    Item("Sona Masoori Rice 25 kg", "1006", D(5), "bag", D("1118.50"), D("1290.00"), 0.25, "pune"),
    Item("Toor Dal 1 kg", "0713", D(0), "kg", D("120.50"), D("145.00"), 3.5, "pune"),
    Item("Moong Dal 1 kg", "0713", D(0), "kg", D("105.50"), D("126.00"), 1.5, "pune"),
    Item("Chana Dal 1 kg", "0713", D(0), "kg", D("77.00"), D("94.00"), 1.8, "pune"),
    Item("Sugar 1 kg", "1701", D(5), "kg", D("37.50"), D("44.00"), 6.0, "pune"),
    Item("Tata Salt 1 kg", "2501", D(0), "pcs", D("22.50"), D("28.00"), 3.0, "pune"),
    Item("Fortune Sunflower Oil 1 L", "1512", D(5), "pcs", D("133.50"), D("156.00"), 4.0, "gujarat"),
    Item("Dhara Groundnut Oil 1 L", "1508", D(5), "pcs", D("165.50"), D("192.00"), 1.6, "gujarat"),
    Item("Amul Ghee 1 L", "0405", D(5), "pcs", D("526.50"), D("595.00"), 0.8, "gujarat"),
    Item("Amul Butter 100 g", "0405", D(5), "pcs", D("49.00"), D("57.00"), 2.0, "gujarat"),
    Item("Amul Taaza Milk 500 ml", "0401", D(0), "pcs", D("24.50"), D("28.00"), 18.0, "pune"),
    Item("Amul Paneer 200 g", "0406", D(0), "pcs", D("77.00"), D("90.00"), 1.5, "gujarat"),
    Item("Tata Tea Gold 500 g", "0902", D(5), "pcs", D("249.00"), D("290.00"), 1.6, "hul"),
    Item("Bru Instant Coffee 100 g", "2101", D(5), "pcs", D("249.00"), D("295.00"), 0.6, "hul"),
    Item("Parle-G Biscuits 800 g", "1905", D(5), "pcs", D("75.00"), D("90.00"), 3.0, "pune"),
    Item("Britannia Good Day 200 g", "1905", D(5), "pcs", D("35.50"), D("43.00"), 3.0, "pune"),
    Item("Maggi Noodles 12-pack", "1902", D(5), "pcs", D("141.00"), D("168.00"), 1.8, "hul"),
    Item("Haldiram Bhujia 400 g", "2106", D(5), "pcs", D("92.00"), D("110.00"), 1.8, "pune"),
    Item("Cadbury Dairy Milk 50 g", "1806", D(5), "pcs", D("37.50"), D("45.00"), 5.0, "pune"),
    Item("Kissan Tomato Ketchup 1 kg", "2103", D(5), "pcs", D("120.50"), D("143.00"), 0.7, "hul"),
    Item("Everest Garam Masala 100 g", "0910", D(5), "pcs", D("73.50"), D("88.00"), 1.0, "pune"),
    Item("MDH Chilli Powder 200 g", "0904", D(5), "pcs", D("67.50"), D("82.00"), 1.2, "pune"),
    Item("Bisleri Water 1 L", "2201", D(5), "pcs", D("15.00"), D("19.00"), 9.0, "pune"),
    Item("Coca-Cola 750 ml", "2202", D(40), "pcs", D("24.50"), D("30.00"), 4.0, "pune"),
    Item("Lifebuoy Soap 4x100 g", "3401", D(5), "pcs", D("111.00"), D("132.00"), 1.6, "hul"),
    Item("Colgate Strong Teeth 200 g", "3306", D(5), "pcs", D("92.00"), D("110.00"), 1.4, "hul"),
    Item("Clinic Plus Shampoo 340 ml", "3305", D(5), "pcs", D("165.50"), D("196.00"), 0.6, "hul"),
    Item("Parachute Coconut Oil 500 ml", "1513", D(5), "pcs", D("186.00"), D("219.00"), 0.8, "hul"),
    Item("Surf Excel Easy Wash 1 kg", "3402", D(18), "pcs", D("111.00"), D("132.00"), 1.6, "hul"),
    Item("Vim Dishwash Bar 3-pack", "3402", D(18), "pcs", D("49.00"), D("58.00"), 1.5, "hul"),
    Item("Harpic Toilet Cleaner 500 ml", "3402", D(18), "pcs", D("86.50"), D("104.00"), 0.5, "hul"),
    Item("Good Knight Refill", "3808", D(18), "pcs", D("60.00"), D("72.00"), 0.8, "hul"),
    Item("Cycle Agarbatti", "3307", D(5), "pcs", D("41.50"), D("50.00"), 1.0, "pune"),
    Item("Classmate Notebook 172 pg", "4820", D(0), "pcs", D("43.00"), D("52.00"), 1.0, "pune"),
    Item("Eggs (tray of 30)", "0407", D(0), "tray", D("158.00"), D("186.00"), 1.0, "pune"),
]

SUPPLIERS = {
    "pune": ("Pune Wholesale Mart", make_gstin("27", "AAFCP4821K"), "27"),
    "hul": ("Sai FMCG Distributors", make_gstin("27", "ABQFS7310M"), "27"),
    "gujarat": ("Gujarat Agro Foods LLP", make_gstin("24", "AAKFG2290D"), "24"),
}

MONTHLY_EXPENSES = [
    # (category, party, gstin, amount before GST, gst %, day of month)
    ("Rent", "Mr. Vinod Kulkarni (landlord)", None, D("15000.00"), D(0), 1),
    ("Salaries", "Shop helper", None, D("12000.00"), D(0), 1),
    ("Internet & phone", "Kothrud Broadband Services", make_gstin("27", "AAJFK6363G"), D("999.00"), D(18), 5),
    ("Packaging", "Shree Plastics", make_gstin("27", "BXZPS4417Q"), D("1450.00"), D(18), 10),
]

# Festival weeks get a sales bump: Ganesh Chaturthi ×1.25, Navratri/Dussehra ×1.2, Diwali ×1.45.
FESTIVALS = [(start, end, bump) for (start, end, _), bump in zip(CORE_FESTIVALS, (1.25, 1.2, 1.45), strict=True)]


def demand_multiplier(day: date) -> float:
    m = 1.25 if day.weekday() == 6 else 1.1 if day.weekday() == 5 else 1.0
    for start, end, bump in FESTIVALS:
        if start <= day <= end:
            m *= bump
    return m


def build_invoice(shop: Shop, kind: str, day: date, lines: list[tuple[Product, Item, Decimal, Decimal]], **fields) -> Invoice:
    """lines: (product, item, qty, rate_before_gst). Totals rounded to the rupee like a printed bill."""
    supply = fields.pop("supply_type", "intra")
    items: list[InvoiceItem] = []
    computed = []
    for n, (product, item, qty, rate) in enumerate(lines, start=1):
        t = compute_line(qty, rate, item.gst, supply)
        computed.append(t)
        items.append(
            InvoiceItem(
                shop_id=shop.id,
                product_id=product.id,
                line_no=n,
                name=item.name,
                hsn=item.hsn,
                qty=qty,
                unit=item.unit,
                rate_before_gst=rate,
                gst_percent=item.gst,
                taxable_value=t.taxable_value,
                cgst=t.cgst,
                sgst=t.sgst,
                igst=t.igst,
                line_total=t.line_total,
            )
        )
    totals = compute_invoice(computed)
    totals = compute_invoice(computed, rupee_round_off(totals.grand_total))
    return Invoice(
        shop_id=shop.id,
        kind=kind,
        date=day,
        supply_type=supply,
        taxable_value=totals.taxable_value,
        cgst=totals.cgst,
        sgst=totals.sgst,
        igst=totals.igst,
        tax_total=totals.tax_total,
        round_off=totals.round_off,
        grand_total=totals.grand_total,
        printed_total=totals.grand_total,
        source="seed",
        items=items,
        **fields,
    )


def expense_invoice(shop: Shop, day: date, category: str, party: str, gstin: str | None, amount: Decimal, gst: Decimal, number: str) -> Invoice:
    t = compute_line(D(1), amount, gst, "intra")
    return Invoice(
        shop_id=shop.id,
        kind="expense",
        date=day,
        invoice_number=number,
        party_name=party,
        party_gstin=gstin,
        party_state_code=gstin[:2] if gstin else None,
        supply_type="intra",
        expense_category=category,
        taxable_value=t.taxable_value,
        cgst=t.cgst,
        sgst=t.sgst,
        igst=t.igst,
        tax_total=t.tax,
        grand_total=t.line_total,
        printed_total=t.line_total,
        source="seed",
        items=[
            InvoiceItem(
                shop_id=shop.id,
                line_no=1,
                name=category,
                qty=D(1),
                unit="nos",
                rate_before_gst=amount,
                gst_percent=gst,
                taxable_value=t.taxable_value,
                cgst=t.cgst,
                sgst=t.sgst,
                igst=t.igst,
                line_total=t.line_total,
            )
        ],
    )


def seed_demo(db: Session, today: date | None = None, days: int | None = None) -> Shop:
    today = today or date.today()
    rng = random.Random(2026)
    if days:  # a short history, e.g. 21 days to show the forecast's minimum
        start = today - timedelta(days=days - 1)
    else:
        month = today.month - 4
        start = date(today.year + (month - 1) // 12, (month - 1) % 12 + 1, 1)  # 1st of the month 4 months back

    shop = Shop(
        name="Shree Ganesh Kirana Stores",
        legal_name="Shree Ganesh Kirana Stores (Prop. Ganesh Patil)",
        gstin=make_gstin(SHOP_STATE, "BPLPP5521H"),
        state_code=SHOP_STATE,
        address="Shop 4, Sai Nagar, Kothrud, Pune 411038",
        phone="+91 98220 12345",
    )
    db.add(shop)
    db.flush()
    db.add(
        User(
            shop_id=shop.id,
            email=DEMO_EMAIL,
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Ganesh Patil",
            role="owner",
            email_verified_at=datetime.now(UTC),
        )
    )

    products = {}
    for item in CATALOG:
        p = Product(
            shop_id=shop.id, name=item.name, name_key=name_key(item.name), hsn=item.hsn,
            default_gst_percent=item.gst, unit=item.unit,
        )
        products[item.name] = p
    db.add_all(products.values())
    db.flush()

    invoices: list[Invoice] = []
    weekly_units: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    bill_no = 0
    day = start
    while day <= today:
        mult = demand_multiplier(day)
        # Restock runs: Monday (covers Mon–Wed) and Thursday (covers Thu–Sun).
        week_start = day - timedelta(days=day.weekday() if day.weekday() < 3 else day.weekday() - 3)
        n_bills = max(10, int(rng.gauss(30, 5) * mult))
        weights = [i.demand for i in CATALOG]
        for _ in range(n_bills):
            n_lines = min(len(CATALOG), max(1, int(rng.expovariate(1 / 2.6)) + 1))
            chosen = {i.name: i for i in rng.choices(CATALOG, weights=weights, k=n_lines)}.values()
            lines = []
            for item in chosen:
                qty = D(max(1, round(rng.expovariate(1.2) + 0.6)))
                # Occasional small discount off list price.
                rate = item.sell if rng.random() > 0.15 else money(item.sell * D("0.97"))
                lines.append((products[item.name], item, qty, rate))
                weekly_units[week_start][item.name] += qty
            bill_no += 1
            invoices.append(
                build_invoice(
                    shop, "sale", day, lines,
                    invoice_number=f"SGK/{bill_no:05d}",
                    party_name="Walk-in customer",
                    payment_status="paid",
                )
            )
        day += timedelta(days=1)

    # Each restock run buys roughly what that half-week sold (stock on hand absorbs the gap), per supplier.
    purchase_no = defaultdict(int)
    bought: dict[str, Decimal] = defaultdict(Decimal)
    for week_start in sorted(weekly_units):
        bill_day = max(week_start, start)
        if bill_day > today:
            continue
        by_supplier: dict[str, list] = defaultdict(list)
        for name, units in weekly_units[week_start].items():
            item = next(i for i in CATALOG if i.name == name)
            qty = D(math.ceil(float(units) * rng.uniform(0.95, 1.0)))
            by_supplier[item.supplier].append((products[name], item, qty, item.buy))
            bought[name] += qty
        for key, lines in by_supplier.items():
            party, gstin, state = SUPPLIERS[key]
            purchase_no[key] += 1
            recent = (today - bill_day).days < 14
            invoices.append(
                build_invoice(
                    shop, "purchase", bill_day, lines,
                    invoice_number=f"{key.upper()[:3]}-{bill_day:%y%m}-{purchase_no[key]:03d}",
                    party_name=party,
                    party_gstin=gstin,
                    party_state_code=state,
                    supply_type="inter" if state != SHOP_STATE else "intra",
                    payment_status="unpaid" if recent else "paid",
                    due_date=bill_day + timedelta(days=15),
                )
            )

    # Monthly expenses + a variable electricity bill.
    month_start = start
    exp_no = 0
    while month_start <= today:
        for category, party, gstin, amount, gst, dom in MONTHLY_EXPENSES:
            d = month_start.replace(day=dom)
            if start <= d <= today:
                exp_no += 1
                invoices.append(expense_invoice(shop, d, category, party, gstin, amount, gst, f"EXP-{exp_no:04d}"))
        bill_day = month_start.replace(day=18)
        if start <= bill_day <= today:
            exp_no += 1
            amount = money(D(rng.randint(2600, 3900)))
            invoices.append(expense_invoice(
                shop, bill_day, "Electricity", "MSEDCL", None, amount, D(0), f"EXP-{exp_no:04d}"
            ))
        month_start = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)

    # Opening stock on the first day: covers what purchases fall short of sales, plus 2–20 days of sales left today,
    # so a few products show as running low. Own random stream, so the bills above stay the same as before.
    stock_rng = random.Random(7)
    span = (today - start).days + 1
    for item in CATALOG:
        sold = sum(week[item.name] for week in weekly_units.values())
        if not sold:
            continue
        left = float(sold) / span * stock_rng.uniform(2, 20)
        qty = D(math.ceil(max(Decimal(0), sold - bought[item.name]) + D(left)))
        db.add(StockAdjustment(shop_id=shop.id, product_id=products[item.name].id, date=start, qty=qty, reason="opening"))

    db.add_all(invoices)
    db.flush()
    return shop


def delete_demo(db: Session) -> None:
    shop_id = db.scalar(select(User.shop_id).where(User.email == DEMO_EMAIL))
    if shop_id:
        db.execute(delete(Shop).where(Shop.id == shop_id))  # cascades to everything


DEMO_DAYS = 21  # the live demo keeps 3 weeks of bills, the least the sales forecast needs


def refresh_demo(db: Session, today: date) -> bool:
    """Rebuild the shared demo shop if it wasn't built today (IST), so whatever visitors change lasts a day at most.

    Called on demo sign-in on the live site. Returns True when it rebuilt the shop. The caller commits.
    """
    db.execute(text("SELECT pg_advisory_xact_lock(20261220)"))  # visitors signing in together rebuild it once
    built = db.scalar(select(Shop.created_at).join(User, User.shop_id == Shop.id).where(User.email == DEMO_EMAIL))
    if built is not None and built.astimezone(IST).date() >= today:
        return False
    delete_demo(db)
    seed_demo(db, today=today, days=DEMO_DAYS)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete the demo shop first")
    parser.add_argument("--days", type=int, help="days of bills ending today (default: from the 1st, 4 months back)")
    args = parser.parse_args()

    with new_session() as db:
        if args.reset:
            delete_demo(db)
        elif db.scalar(select(User.id).where(User.email == DEMO_EMAIL)):
            print(f"Demo shop already exists — sign in as {DEMO_EMAIL}. Use --reset to recreate it.")
            return
        shop = seed_demo(db, days=args.days)
        db.commit()
        counts = {
            kind: db.query(Invoice).filter(Invoice.shop_id == shop.id, Invoice.kind == kind).count()
            for kind in ("sale", "purchase", "expense")
        }
        print(f"Seeded '{shop.name}': {counts}")
        print(f"Sign in as {DEMO_EMAIL} (the demo password is in the README)")


if __name__ == "__main__":
    main()
