"""Sales forecast: learns a weekly pattern, reports its accuracy, needs enough history, and stays inside one shop."""

from datetime import date, timedelta

import pytest

from app.core.dates import festival_on
from app.db import new_session
from app.models import Shop
from app.services.forecast import MIN_HISTORY, sales_forecast
from tests.conftest import signup
from tests.test_analytics import _inv

TODAY = date(2026, 7, 31)  # Friday; no festivals in the history, so only the weekly pattern matters


def _shop_with_sales(db, name: str, days: int, daily) -> Shop:
    """One sale bill per product per day; daily(product, day) -> units (0 = no bill)."""
    shop = Shop(name=name, state_code="27")
    db.add(shop)
    db.commit()
    with new_session(shop.id) as s:
        for back in range(days):
            day = TODAY - timedelta(days=back)
            for product in ("Atta 5 kg", "Sugar 1 kg"):
                units = daily(product, day)
                if units:
                    _inv(s, shop, "sale", day, "100", "5", name=product, qty=str(units))
        s.commit()
    return shop


def weekly_pattern(product: str, day: date) -> int:
    # Atta: 10 a day, 30 on Sundays. Sugar: a steady 5 a day.
    if product == "Atta 5 kg":
        return 30 if day.weekday() == 6 else 10
    return 5


def test_learns_the_weekly_pattern_and_reports_accuracy(db):
    shop = _shop_with_sales(db, "A", 84, weekly_pattern)
    f = sales_forecast(db, shop.id, TODAY)

    assert f.message is None and f.history_start == TODAY - timedelta(days=83)
    assert f.days == [TODAY + timedelta(days=h) for h in range(1, 8)]
    atta, sugar = f.products  # sorted by expected units, highest first
    assert (atta.name, sugar.name) == ("Atta 5 kg", "Sugar 1 kg")

    sunday = f.days.index(date(2026, 8, 2))
    weekdays = [v for i, v in enumerate(atta.daily) if i != sunday]
    assert atta.daily[sunday] > 2 * max(weekdays)  # the Sunday peak is learned
    assert atta.next_7 == pytest.approx(90, rel=0.1)  # 6 x 10 + 30
    assert sugar.next_7 == pytest.approx(35, rel=0.1)
    assert atta.last_7 == 90 and sugar.last_7 == 35

    acc = f.accuracy
    assert acc is not None and acc.holdout_days == 28 and acc.average_days == 28
    assert acc.wape_model < 10  # a perfectly regular pattern is easy
    assert acc.wape_last_week == 0  # ...and "same weekday last week" is exact for it


def test_short_history_forecasts_from_three_weeks(db):
    shop = _shop_with_sales(db, "A", MIN_HISTORY, weekly_pattern)
    f = sales_forecast(db, shop.id, TODAY)
    assert f.message is None and f.accuracy is None  # a forecast, but no week left over to test it on
    atta, sugar = f.products
    assert atta.name == "Atta 5 kg" and atta.next_7 > sugar.next_7 > 0


def test_short_history_tests_accuracy_on_whole_weeks(db):
    shop = _shop_with_sales(db, "A", 35, weekly_pattern)  # 14 for features, 7 to train, 14 to test
    acc = sales_forecast(db, shop.id, TODAY).accuracy
    assert acc is not None and acc.holdout_days == 14 and acc.average_days == 7
    assert acc.wape_last_week == 0


def test_needs_enough_history(db):
    shop = _shop_with_sales(db, "A", MIN_HISTORY - 1, weekly_pattern)
    f = sales_forecast(db, shop.id, TODAY)
    assert f.products == [] and f.accuracy is None
    assert f"{MIN_HISTORY} days" in f.message and f"{MIN_HISTORY - 1} so far" in f.message


def test_no_sales_yet(db):
    shop = Shop(name="Empty", state_code="27")
    db.add(shop)
    db.commit()
    f = sales_forecast(db, shop.id, TODAY)
    assert f.products == [] and f.message == "No product sales recorded yet."


def test_other_shops_sales_never_used(db):
    a = _shop_with_sales(db, "A", 84, weekly_pattern)
    b = _shop_with_sales(db, "B", 84, lambda product, day: 500)  # far bigger numbers, must not leak into A
    fa, fb = sales_forecast(db, a.id, TODAY), sales_forecast(db, b.id, TODAY)
    assert {p.name: p.last_7 for p in fa.products} == {"Atta 5 kg": 90, "Sugar 1 kg": 35}
    assert {p.name: p.last_7 for p in fb.products} == {"Atta 5 kg": 3500, "Sugar 1 kg": 3500}
    assert {p.product_id for p in fa.products}.isdisjoint({p.product_id for p in fb.products})


def test_endpoint_needs_sign_in_and_answers_for_a_new_shop(client):
    assert client.get("/api/analytics/forecast").status_code == 401
    signup(client)
    res = client.get("/api/analytics/forecast")
    assert res.status_code == 200
    body = res.json()
    assert body["products"] == [] and body["accuracy"] is None and body["message"] == "No product sales recorded yet."
    assert len(body["days"]) == 7


def test_festival_calendar():
    assert festival_on(date(2026, 11, 8)) == "Diwali"
    assert festival_on(date(2026, 9, 14)) == "Ganesh Chaturthi"
    assert festival_on(date(2026, 7, 31)) is None
