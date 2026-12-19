"""Two-step login: setup, sign-in with an authenticator code or a backup code, reuse refused, lockout, turning it off."""

import time

from fastapi.testclient import TestClient

from app.core.totp import code_at
from app.main import app
from app.seed.demo import DEMO_EMAIL, DEMO_PASSWORD, seed_demo
from tests.conftest import SIGNUP, signup

LOGIN = {"email": SIGNUP["email"], "password": SIGNUP["password"]}


def _code(secret: str, ahead: int = 0) -> str:
    return code_at(secret, int(time.time() // 30) + ahead)


def _turn_on(client) -> tuple[str, list[str]]:
    setup = client.post("/api/auth/two-step/setup").json()
    assert setup["qr_svg"].startswith("data:image/svg+xml") and setup["otpauth_url"].startswith("otpauth://totp/")
    assert client.post("/api/auth/two-step/enable", json={"code": "000000" if _code(setup["secret"]) != "000000" else "111111"}).status_code == 422
    res = client.post("/api/auth/two-step/enable", json={"code": _code(setup["secret"])})
    assert res.status_code == 200, res.text
    return setup["secret"], res.json()["backup_codes"]


def test_full_two_step_flow(client):
    signup(client)
    other_device = TestClient(app)
    assert other_device.post("/api/auth/login", json=LOGIN).status_code == 200

    secret, backups = _turn_on(client)
    assert len(backups) == 8
    assert client.get("/api/auth/me").json()["user"]["totp_enabled"] is True  # this device stays signed in
    assert other_device.get("/api/auth/me").status_code == 401  # every other device is signed out

    # Password alone now only half signs in.
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json=LOGIN).json() == {"two_step_required": True}
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login/code", json={"code": _code(secret)}).status_code == 422  # used to turn it on
    res = client.post("/api/auth/login/code", json={"code": _code(secret, ahead=1)})
    assert res.status_code == 200, res.text
    assert client.get("/api/auth/me").status_code == 200

    # A backup code works once.
    for expected in (200, 422):
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json=LOGIN)
        assert client.post("/api/auth/login/code", json={"code": backups[0].upper()}).status_code == expected
    assert client.post("/api/auth/login/code", json={"code": backups[1]}).status_code == 200

    # Turning it off needs a code; then the password is enough again.
    assert client.post("/api/auth/two-step/disable", json={"code": "zzzz-zzzz"}).status_code == 422
    assert client.post("/api/auth/two-step/disable", json={"code": backups[2]}).status_code == 200
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json=LOGIN).json()["user"]["totp_enabled"] is False


def test_code_step_needs_the_password_first_and_locks_after_10_wrong_codes(client):
    signup(client)
    secret, _ = _turn_on(client)
    stranger = TestClient(app)
    assert stranger.post("/api/auth/login/code", json={"code": _code(secret, ahead=1)}).status_code == 401

    client.post("/api/auth/logout")
    client.post("/api/auth/login", json=LOGIN)
    for _ in range(10):
        assert client.post("/api/auth/login/code", json={"code": "aaaa-aaaa"}).status_code == 422
    assert client.post("/api/auth/login/code", json={"code": _code(secret, ahead=1)}).status_code == 429


def test_demo_account_cannot_turn_it_on(db, client):
    seed_demo(db, days=21)
    db.commit()
    assert client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}).status_code == 200
    assert client.post("/api/auth/two-step/setup").status_code == 403
