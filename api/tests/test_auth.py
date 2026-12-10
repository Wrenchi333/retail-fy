from app.config import get_settings
from app.core.india import gstin_check_char
from tests.conftest import SIGNUP, signup

COOKIE = get_settings().cookie_name


def test_signup_sets_httponly_cookie_and_me_works(client):
    res = client.post("/api/auth/signup", json=SIGNUP)
    assert res.status_code == 201
    set_cookie = res.headers["set-cookie"]
    assert f"{COOKIE}=" in set_cookie and "HttpOnly" in set_cookie and "SameSite=lax" in set_cookie

    me = client.get("/api/auth/me").json()
    assert me["user"]["email"] == "owner@example.com"
    assert me["user"]["role"] == "owner"
    assert me["shop"]["name"] == "Test Kirana"
    assert me["shop"]["state_name"] == "Maharashtra"
    assert "password_hash" not in me["user"]


def test_email_is_case_insensitive_and_unique(client):
    signup(client, email="Owner@Example.com")
    res = client.post("/api/auth/signup", json={**SIGNUP, "email": "OWNER@example.com"})
    assert res.status_code == 409


def test_login_and_wrong_password(client):
    signup(client)
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "nope-nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"}).status_code == 401
    res = client.post("/api/auth/login", json={"email": "OWNER@example.com", "password": SIGNUP["password"]})
    assert res.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_failed_logins_for_others_do_not_lock_out_a_user(client):
    # Everyone arrives from the same IP (the web proxy); strangers' typos must never block this user.
    signup(client)
    for i in range(300):
        client.post("/api/auth/login", json={"email": f"someone{i}@example.com", "password": "wrong-pass"})
    res = client.post("/api/auth/login", json={"email": "owner@example.com", "password": SIGNUP["password"]})
    assert res.status_code == 200


def test_signups_have_an_overall_cap_that_headers_cannot_dodge(client, monkeypatch):
    from app.api.routes import auth

    monkeypatch.setattr(auth.signup_limiter, "limit", 3)
    for i in range(3):
        headers = {"X-Forwarded-For": f"10.0.0.{i}"}  # a faked client IP changes nothing
        assert client.post("/api/auth/signup", json={**SIGNUP, "email": f"u{i}@example.com"}, headers=headers).status_code == 201
        client.cookies.clear()
    res = client.post("/api/auth/signup", json={**SIGNUP, "email": "u3@example.com"}, headers={"X-Forwarded-For": "10.9.9.9"})
    assert res.status_code == 429


def test_rate_limiter_forgets_old_keys(monkeypatch):
    from app.core import rate_limit

    clock = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: clock[0])
    rl = rate_limit.RateLimiter(limit=2, window_seconds=60)
    assert not rl.is_limited("never-seen") and len(rl) == 0  # checking doesn't create keys
    rl.hit("a")
    rl.hit("a")
    assert rl.is_limited("a") and len(rl) == 1
    clock[0] += 61
    assert not rl.is_limited("a") and len(rl) == 0  # expired keys are dropped


def test_login_is_rate_limited(client):
    signup(client)
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "owner@example.com", "password": "wrong-pass"})
    res = client.post("/api/auth/login", json={"email": "owner@example.com", "password": SIGNUP["password"]})
    assert res.status_code == 429


def test_signup_validation(client):
    bad = [
        {"password": "short"},
        {"email": "not-an-email"},
        {"state_code": "99"},
        {"gstin": "27ABCDE1234F1Z5"},  # wrong checksum (…Z0 would be valid)
        {"shop_name": "   "},
        {"is_admin": True},  # unknown field
    ]
    for override in bad:
        assert client.post("/api/auth/signup", json={**SIGNUP, **override}).status_code == 422, override


def test_gstin_must_match_state(client):
    gstin = "24AAPFU0939F1Z" + gstin_check_char("24AAPFU0939F1Z")
    res = client.post("/api/auth/signup", json={**SIGNUP, "gstin": gstin.lower()})
    assert res.status_code == 422


def test_tampered_or_missing_cookie_is_rejected(client):
    signup(client)
    token = client.cookies[COOKIE]
    client.cookies.clear()
    client.cookies.set(COOKIE, token[:-2] + ("aa" if not token.endswith("aa") else "bb"))
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.clear()
    assert client.get("/api/auth/me").status_code == 401


def test_token_version_bump_logs_out(client, db):
    from app.models import User

    signup(client)
    user = db.query(User).one()
    user.token_version += 1
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_foreign_origin_cannot_post(client):
    res = client.post("/api/auth/signup", json=SIGNUP, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403


def test_update_shop(client):
    signup(client)
    gstin = "27AAPFU0939F1Z" + gstin_check_char("27AAPFU0939F1Z")
    res = client.patch("/api/shop", json={"name": "New Name", "gstin": gstin, "phone": "+91 98220 12345"})
    assert res.status_code == 200, res.text
    assert res.json()["gstin"] == gstin
    assert client.patch("/api/shop", json={"state_code": "24"}).status_code == 422  # GSTIN is for 27


def test_states_list(client):
    states = client.get("/api/meta/states").json()
    assert {"code": "27", "name": "Maharashtra"} in states


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_logout_revokes_the_session_cookie(client):
    signup(client)
    stolen = client.cookies.get(get_settings().cookie_name)
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set(get_settings().cookie_name, stolen)  # replaying the old cookie must not work
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/logout").status_code == 200  # signing out again is harmless
