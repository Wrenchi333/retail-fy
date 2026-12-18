from datetime import date
from decimal import Decimal

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select

from app.db import get_engine, new_session
from app.models import Base, Invoice, InvoiceItem
from app.seed.demo import DEMO_EMAIL, seed_demo


def test_models_match_migrations():
    with get_engine().connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        diff = compare_metadata(ctx, Base.metadata)
    # Expression indexes (coalesce) can't be compared by Alembic and are skipped with a warning.
    assert diff == [], diff


def test_demo_seed_is_consistent(db):
    shop = seed_demo(db, today=date(2026, 11, 26))
    db.commit()
    with new_session(shop.id) as s:
        counts = dict(s.execute(select(Invoice.kind, func.count()).group_by(Invoice.kind)).all())
        assert counts["sale"] > 2000 and counts["purchase"] > 40 and counts["expense"] >= 20
        assert s.scalar(select(func.min(Invoice.date))) == date(2026, 7, 1)
        assert s.scalar(select(func.max(Invoice.date))) == date(2026, 11, 26)

        # Stored header totals equal the sum of their lines.
        sums = s.execute(
            select(Invoice.id, Invoice.taxable_value, func.sum(InvoiceItem.taxable_value))
            .join(InvoiceItem, InvoiceItem.invoice_id == Invoice.id)
            .group_by(Invoice.id)
        ).all()
        assert all(header == lines for _, header, lines in sums)

        # Supplier in Gujarat → IGST only.
        inter = s.scalars(select(Invoice).where(Invoice.supply_type == "inter")).first()
        assert inter.igst > 0 and inter.cgst == 0 and inter.party_gstin.startswith("24")

        # Sales grand totals are whole rupees, like printed bills.
        sale = s.scalars(select(Invoice).where(Invoice.kind == "sale")).first()
        assert sale.grand_total == sale.grand_total.quantize(Decimal(1))

        assert s.scalar(select(func.count()).select_from(Invoice).where(Invoice.source != "seed")) == 0


def test_demo_account_can_sign_in(db, client):
    from app.seed.demo import DEMO_PASSWORD

    seed_demo(db, today=date(2026, 8, 5))
    db.commit()
    res = client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert res.status_code == 200, res.text
    assert res.json()["shop"]["name"] == "Shree Ganesh Kirana Stores"


def test_short_demo_shows_a_forecast(db):
    from app.services.forecast import MIN_HISTORY, sales_forecast

    today = date(2026, 11, 26)
    shop = seed_demo(db, today=today, days=MIN_HISTORY)
    db.commit()
    with new_session(shop.id) as s:
        assert s.scalar(select(func.min(Invoice.date))) == date(2026, 11, 6)  # nothing before the 21 days
        f = sales_forecast(s, shop.id, today)
    assert f.message is None and f.products and f.accuracy is None
