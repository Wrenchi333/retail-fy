"""Email check on sign-up and "forgot password": links work once, expire, and don't reveal which emails have accounts."""

import re
import uuid
from app.core.security import create_purpose_token
from tests.conftest import SIGNUP, signup

LOGIN = {"email": SIGNUP["email"], "password": SIGNUP["password"]}


def _token(mail: dict) -> str:
    return re.search(r"token=([\w.-]+)", mail["body"]).group(1)


def test_signup_sends_a_link_that_confirms_the_email(client, outbox):
    me = signup(client)
    assert me["user"]["email_verified_at"] is None
    assert [m["to"] for m in outbox] == [SIGNUP["email"]]
    assert "http://localhost:3001/verify-email?token=" in outbox[0]["body"]

    assert client.post("/api/auth/email/verify", json={"token": "not-a-real-token"}).status_code == 400
    res = client.post("/api/auth/email/verify", json={"token": _token(outbox[0])})
    assert res.status_code == 200, res.text
    assert client.get("/api/auth/me").json()["user"]["email_verified_at"] is not None
    assert client.post("/api/auth/email/resend").status_code == 409  # nothing to resend


def test_resend_is_limited_to_3_an_hour(client, outbox):
    signup(client)  # 1st email
    assert client.post("/api/auth/email/resend").status_code == 200
    assert client.post("/api/auth/email/resend").status_code == 200
    assert client.post("/api/auth/email/resend").status_code == 429
    assert len(outbox) == 3


def test_forgot_and_reset_password(client, outbox):
    signup(client)
    other_device = client.__class__(client.app)
    assert other_device.post("/api/auth/login", json=LOGIN).status_code == 200
    outbox.clear()

    unknown = client.post("/api/auth/password/forgot", json={"email": "nobody@example.com"})
    known = client.post("/api/auth/password/forgot", json={"email": SIGNUP["email"].upper()})
    assert unknown.json() == known.json()  # same answer either way
    assert [m["to"] for m in outbox] == [SIGNUP["email"]]
    token = _token(outbox[0])

    assert client.post("/api/auth/password/reset", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/auth/password/reset", json={"token": token, "password": "brand-new-pass-2"}).status_code == 200
    assert client.post("/api/auth/password/reset", json={"token": token, "password": "another-pass-3"}).status_code == 400  # used
    assert other_device.get("/api/auth/me").status_code == 401  # every device signed out
    assert client.post("/api/auth/login", json=LOGIN).status_code == 401
    res = client.post("/api/auth/login", json={**LOGIN, "password": "brand-new-pass-2"})
    assert res.status_code == 200 and res.json()["user"]["email_verified_at"] is not None  # the inbox was proven


def test_tokens_are_kept_to_their_purpose_and_expire(client, outbox):
    me = signup(client)
    user_id = me["user"]["id"]
    verify = _token(outbox[0])
    assert client.post("/api/auth/password/reset", json={"token": verify, "password": "brand-new-pass-2"}).status_code == 400
    expired = create_purpose_token("verify", uuid.UUID(user_id), -1, email=SIGNUP["email"])
    assert client.post("/api/auth/email/verify", json={"token": expired}).status_code == 400
    client.cookies.clear()
    client.cookies.set("rfy_session", verify)  # an email link is never a session
    assert client.get("/api/auth/me").status_code == 401


def test_forgot_is_limited_per_email(client, outbox):
    signup(client)
    outbox.clear()
    for _ in range(5):
        assert client.post("/api/auth/password/forgot", json={"email": SIGNUP["email"]}).status_code == 200
    assert len(outbox) == 3
