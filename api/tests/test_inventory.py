"""Stock in hand = bought − sold + adjustments; the API, the assistant tool and shop isolation."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.chat import tools
from app.db import new_session
from app.models import Product, Shop
from app.seed.demo import seed_demo
from app.services.inventory import stock_levels
from tests.conftest import signup
from tests.test_analytics import _inv
from tests.test_invoices import gstin

D = Decimal
TODAY = date(2026, 4, 10)


@pytest.fixture
def shop(db):
    a, b = Shop(name="A", state_code="27"), Shop(name="B", state_code="27")
    db.add_all([a, b])
    db.commit()
    with new_session(a.id) as s:
        _inv(s, a, "purchase", date(2026, 4, 1), "100", "5", gstin("27"), name="Atta", qty="10")
        _inv(s, a, "purchase", date(2026, 4, 2), "130", "5", gstin("27"), name="Atta", qty="10")  # avg cost 115
        _inv(s, a, "sale", date(2026, 4, 3), "150", "5", name="Atta", qty="12")
        _inv(s, a, "sale", date(2026, 4, 4), "40", "18", name="Cola", qty="3")  # sold, never bought
        _inv(s, a, "sale", date(2026, 4, 20), "150", "5", name="Atta", qty="5")  # after TODAY: not counted
        s.commit()
    with new_session(b.id) as s:
        _inv(s, b, "purchase", date(2026, 4, 1), "100", "5", gstin("27"), name="Atta", qty="999")
        s.commit()
    return a


def test_stock_is_bought_minus_sold_plus_adjustments(db, shop):
    inv = stock_levels(db, shop.id, TODAY)
    by = {s.name: s for s in inv.items}
    assert set(by) == {"Atta", "Cola"}  # shop B's products never appear
    assert by["Atta"].in_stock == 8 and by["Atta"].avg_cost == D("115.00") and by["Atta"].stock_value == D("920.00")
    assert by["Atta"].last_sold == date(2026, 4, 3)
    assert by["Cola"].in_stock == -3 and by["Cola"].status == "out" and by["Cola"].stock_value is None
    assert inv.items[0].name == "Cola"  # out of stock comes first
    assert inv.stock_value == D("920.00")
    assert inv.forecast_message  # 10 days of sales: too short for a forecast, so no "days left"
    assert by["Atta"].days_left is None and by["Atta"].status == "ok"


def test_adjustment_api(client, db):
    me = signup(client)
    with new_session() as s:
        shop = s.get(Shop, me["shop"]["id"])
    with new_session(shop.id) as s:
        _inv(s, shop, "purchase", date(2026, 4, 1), "50", "5", gstin("27"), name="Rice", qty="4")
        s.commit()
        rice = s.scalar(select(Product.id))
    res = client.post("/api/inventory/adjustments", json={"product_id": str(rice), "qty": "-1.5", "reason": "damaged"})
    assert res.status_code == 201, res.text
    res = client.post("/api/inventory/adjustments", json={"product_id": str(rice), "qty": "10", "reason": "opening", "date": "2026-04-01"})
    assert res.status_code == 201, res.text
    body = client.get("/api/inventory").json()
    assert body["items"][0]["name"] == "Rice" and D(body["items"][0]["in_stock"]) == D("12.5")
    assert D(body["stock_value"]) == D("625.00") and body["out_count"] == 0

    bad = [
        {"product_id": str(rice), "qty": "0", "reason": "lost"},
        {"product_id": str(rice), "qty": "1", "reason": "stolen"},
        {"product_id": str(rice), "qty": "1.0001", "reason": "lost"},
        {"product_id": str(rice), "qty": "1", "reason": "lost", "date": "2999-01-01"},
    ]
    for b in bad:
        assert client.post("/api/inventory/adjustments", json=b).status_code == 422, b


def test_cannot_adjust_another_shops_product(client, db, shop):
    other = db.scalar(select(Product.id).where(Product.shop_id == shop.id))
    signup(client)
    res = client.post("/api/inventory/adjustments", json={"product_id": str(other), "qty": "5", "reason": "opening"})
    assert res.status_code == 404
    assert client.get("/api/inventory").json()["items"] == []


def test_demo_shop_stock_and_assistant_tool(db):
    today = date(2026, 11, 26)
    shop = seed_demo(db, today=today)
    db.commit()
    with new_session(shop.id) as s:
        inv = stock_levels(s, shop.id, today)
        out = tools.execute(s, shop.id, "stock_levels", {"only_low": True}, today)
    assert inv.forecast_message is None
    assert all(i.in_stock > 0 for i in inv.items)  # opening stock covers the demo history
    assert any(i.status == "low" for i in inv.items) and any(i.status == "ok" for i in inv.items)
    assert out["running_low"] == len(out["products"]) and all(p["status"] == "low" for p in out["products"])
    assert "error" in tools.execute(db, shop.id, "stock_levels", {"only_low": "yes"}, today)
