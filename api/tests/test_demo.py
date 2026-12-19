"""The shared live demo: rebuilt fresh each day, never locked by wrong passwords, one visitor can't sign out the rest."""

from datetime import date, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.api.routes import auth
from app.core.dates import today_ist
from app.main import app
from app.models import Invoice, Shop, User
from app.seed.demo import DEMO_DAYS, DEMO_EMAIL, DEMO_PASSWORD, refresh_demo, seed_demo

DEMO = {"email": DEMO_EMAIL, "password": DEMO_PASSWORD}


def _demo_shop(db):
    return db.scalar(select(User.shop_id).where(User.email == DEMO_EMAIL))


def test_refresh_rebuilds_once_a_day(db):
    today = today_ist()
    seed_demo(db, today=today, days=DEMO_DAYS)
    db.commit()
    first = _demo_shop(db)
    assert refresh_demo(db, today) is False  # already built today
    db.commit()
    db.execute(delete(Invoice).where(Invoice.shop_id == first))  # a visitor deletes every bill
    db.commit()

    assert refresh_demo(db, today + timedelta(days=1)) is True
    db.commit()
    fresh = _demo_shop(db)
    assert fresh != first and db.scalar(select(func.count()).select_from(Shop)) == 1
    assert db.scalar(select(func.max(Invoice.date)).where(Invoice.shop_id == fresh)) == today + timedelta(days=1)


def test_live_demo_sign_in_rebuilds_a_stale_shop(db, client, monkeypatch):
    seed_demo(db, today=today_ist(), days=DEMO_DAYS)
    db.commit()
    old = _demo_shop(db)
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(environment="prod"))
    monkeypatch.setattr(auth, "today_ist", lambda: today_ist() + timedelta(days=1))
    res = client.post("/api/auth/login", json=DEMO)
    assert res.status_code == 200, res.text
    assert res.json()["shop"]["id"] != str(old)


def test_demo_is_never_locked_and_sign_out_only_signs_out_that_visitor(db, client):
    seed_demo(db, today=date(2026, 8, 5), days=DEMO_DAYS)
    db.commit()
    for _ in range(12):  # more than the 10-try lockout of a normal account
        assert client.post("/api/auth/login", json={**DEMO, "password": "wrong-password"}).status_code == 401
    other = TestClient(app)
    assert client.post("/api/auth/login", json=DEMO).status_code == 200
    assert other.post("/api/auth/login", json=DEMO).status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401  # this visitor is out
    assert other.get("/api/auth/me").status_code == 200  # the other visitor is still in
