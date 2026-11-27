from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import GstRate
from app.seed.gst_rates import AS_OF, GstRateRow, load_csv, upsert_rates
from tests.conftest import signup


@pytest.fixture
def rates(db):
    rows = load_csv()
    upsert_rates(db, rows)
    db.commit()
    return rows


def test_csv_is_valid_and_covers_common_items():
    rows = load_csv()
    assert 80 <= len(rows) <= 150
    by_item = {r.item: r for r in rows}
    # Spot checks against the 56th GST Council release / Feb 2026 tobacco notification.
    assert by_item["Ghee"].rate == 5 and by_item["Ghee"].previous_rate == 12
    assert by_item["Toilet soap (bars)"].rate == 5 and by_item["Toilet soap (bars)"].previous_rate == 18
    assert by_item["UHT milk (long-life cartons)"].rate == 0
    assert by_item["Exercise books, notebooks"].rate == 0
    assert by_item["Cigarettes"].rate == 40
    assert by_item["Bidis"].rate == 18
    assert by_item["Cut and polished diamonds"].rate == Decimal("0.25")
    assert by_item["Gold jewellery, coins and bars"].rate == 3
    assert {r.rate for r in rows} <= {Decimal(x) for x in ("0", "0.25", "3", "5", "18", "40")}


def test_row_validation_rejects_old_slab():
    with pytest.raises(ValueError):
        GstRateRow(item="X", category="Y", hsn="1234", rate=Decimal(12))


def test_upsert_is_idempotent_and_updates(db, rates):
    count = db.scalar(select(func.count()).select_from(GstRate))
    assert count == len(rates)

    changed = [r.model_copy(update={"rate": Decimal(18)}) if r.item == "Sugar" else r for r in rates]
    upsert_rates(db, changed, as_of=date(2026, 4, 1))
    db.commit()
    assert db.scalar(select(func.count()).select_from(GstRate)) == count
    sugar = db.scalar(select(GstRate).where(GstRate.item == "Sugar"))
    db.refresh(sugar)
    assert sugar.rate == 18 and sugar.as_of == date(2026, 4, 1)


def test_if_empty_does_not_overwrite_loaded_rates(db, rates, monkeypatch, capsys):
    import sys

    from app.seed import gst_rates as seed

    sugar = db.scalar(select(GstRate).where(GstRate.item == "Sugar"))
    sugar.rate, sugar.as_of = Decimal(18), date(2026, 4, 1)  # updated by hand after a rate change
    db.commit()
    monkeypatch.setattr(sys, "argv", ["gst_rates", "--if-empty"])
    seed.main()  # what the container runs on every start
    db.refresh(sugar)
    assert sugar.rate == 18 and sugar.as_of == date(2026, 4, 1)
    assert "already loaded" in capsys.readouterr().out


def test_prune_removes_rows_missing_from_file(db, rates):
    upsert_rates(db, rates[:10], prune=True)
    db.commit()
    assert db.scalar(select(func.count()).select_from(GstRate)) == 10


def test_api_requires_sign_in(client, rates):
    assert client.get("/api/gst-rates").status_code == 401


def test_api_lists_and_filters(client, rates):
    signup(client)
    body = client.get("/api/gst-rates").json()
    assert body["count"] == len(rates)
    assert body["as_of"] == AS_OF.isoformat()
    assert body["categories"][:3] == ["Staples", "Dairy", "Bakery"]  # CSV order, not A–Z
    assert body["items"][0]["item"] == "Rice, loose (not pre-packaged)"
    assert [Decimal(s) for s in body["slabs"]] == [Decimal(x) for x in ("0", "0.25", "3", "5", "18", "40")]

    forty = client.get("/api/gst-rates", params={"rate": "40"}).json()["items"]
    assert {i["item"] for i in forty} >= {"Cigarettes", "Pan masala"}
    assert all(Decimal(i["rate"]) == 40 for i in forty)

    dairy = client.get("/api/gst-rates", params={"category": "dairy"}).json()["items"]
    assert dairy and all(i["category"] == "Dairy" for i in dairy)


def test_api_search_uses_keywords_and_ranks_item_matches_first(client, rates):
    signup(client)
    # Hindi keyword
    items = client.get("/api/gst-rates", params={"q": "chini"}).json()["items"]
    assert items[0]["item"] == "Sugar"
    # Multiple words must all match
    items = client.get("/api/gst-rates", params={"q": "atta labelled"}).json()["items"]
    assert [i["item"] for i in items] == ["Wheat atta, pre-packaged and labelled"]
    # Item-name prefix ranks first
    items = client.get("/api/gst-rates", params={"q": "toothpaste"}).json()["items"]
    assert items[0]["item"] == "Toothpaste"
    # HSN search
    assert any(i["item"] == "Safety matches" for i in client.get("/api/gst-rates", params={"q": "3605"}).json()["items"])
    # LIKE wildcards are escaped
    assert client.get("/api/gst-rates", params={"q": "%"}).json()["count"] == 0


def test_rate_table_is_not_shop_scoped(client, rates):
    signup(client, email="a@example.com")
    a = client.get("/api/gst-rates").json()["count"]
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert client.get("/api/gst-rates").json()["count"] == a
