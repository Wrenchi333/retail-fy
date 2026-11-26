"""Shop data isolation: one shop can never read or write another shop's rows."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from app.db import CrossShopWriteError, new_session
from app.models import Invoice, InvoiceItem, Product, Shop, User


def _make_shop(db, name: str) -> Shop:
    shop = Shop(name=name, state_code="27")
    db.add(shop)
    db.flush()
    db.add(User(shop_id=shop.id, email=f"{name.lower()}@example.com", password_hash="x", full_name=name))
    db.add(Product(shop_id=shop.id, name=f"{name} rice", name_key=f"{name.lower()} rice", hsn="1006"))
    db.add(
        Invoice(
            shop_id=shop.id,
            kind="sale",
            date=date(2026, 11, 1),
            taxable_value=Decimal("100.00"),
            grand_total=Decimal("105.00"),
            items=[
                InvoiceItem(
                    shop_id=shop.id, line_no=1, name="rice", qty=Decimal(1), rate_before_gst=Decimal("100.00"),
                    gst_percent=Decimal(5), taxable_value=Decimal("100.00"), cgst=Decimal("2.50"),
                    sgst=Decimal("2.50"), line_total=Decimal("105.00"),
                )
            ],
        )
    )
    db.commit()
    return shop


@pytest.fixture
def two_shops(db):
    return _make_shop(db, "Alpha"), _make_shop(db, "Beta")


def test_scoped_session_only_sees_own_rows(two_shops):
    alpha, beta = two_shops
    with new_session(alpha.id) as s:
        assert [p.name for p in s.scalars(select(Product))] == ["Alpha rice"]
        assert s.scalar(select(func.count()).select_from(Invoice)) == 1
        assert s.scalar(select(func.count(InvoiceItem.id))) == 1
        assert [u.email for u in s.scalars(select(User))] == ["alpha@example.com"]
        # Explicitly asking for the other shop's rows still returns nothing.
        assert s.scalars(select(Invoice).where(Invoice.shop_id == beta.id)).all() == []
        # Joins are filtered too.
        rows = s.execute(select(Invoice.id, InvoiceItem.name).join(InvoiceItem, InvoiceItem.invoice_id == Invoice.id)).all()
        assert len(rows) == 1


def test_get_by_primary_key_of_other_shop_returns_none(two_shops):
    alpha, beta = two_shops
    with new_session() as unscoped:
        beta_invoice_id = unscoped.scalar(select(Invoice.id).where(Invoice.shop_id == beta.id))
    with new_session(alpha.id) as s:
        assert s.get(Invoice, beta_invoice_id) is None


def test_bulk_update_cannot_touch_other_shop(two_shops):
    alpha, beta = two_shops
    with new_session(alpha.id) as s:
        s.execute(update(Product).values(name="hacked"))
        s.commit()
    with new_session() as unscoped:
        names = dict(unscoped.execute(select(Product.shop_id, Product.name)).all())
    assert names[alpha.id] == "hacked"
    assert names[beta.id] == "Beta rice"


def test_new_rows_get_shop_id_and_cross_shop_insert_fails(two_shops):
    alpha, beta = two_shops
    with new_session(alpha.id) as s:
        p = Product(name="Sugar", name_key="sugar")
        s.add(p)
        s.commit()
        assert p.shop_id == alpha.id

        s.add(Product(shop_id=beta.id, name="Sneaky", name_key="sneaky"))
        with pytest.raises(CrossShopWriteError):
            s.flush()


def test_api_me_returns_only_own_shop(client):
    from tests.conftest import signup

    signup(client, email="a@example.com", shop_name="Shop A")
    client.cookies.clear()
    signup(client, email="b@example.com", shop_name="Shop B")
    assert client.get("/api/auth/me").json()["shop"]["name"] == "Shop B"
