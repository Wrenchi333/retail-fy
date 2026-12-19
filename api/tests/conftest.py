"""Tests run against a real Postgres database (TEST_DATABASE_URL, default retailfy_test).

Inside Docker:  docker compose exec api pytest
The schema is built with the real Alembic migrations, and every table is emptied after each test.
"""

import os

import pytest

# Point the app at the test database *before* anything imports app.config / app.db.
_test_url = os.environ.get("TEST_DATABASE_URL")
if not _test_url:
    base = os.environ.get("DATABASE_URL", "postgresql+psycopg://retailfy:retailfy@localhost:5433/retailfy")
    _test_url = base.rsplit("/", 1)[0] + "/retailfy_test"
os.environ["DATABASE_URL"] = _test_url
os.environ["ENVIRONMENT"] = "test"
os.environ["ALLOWED_ORIGINS"] = "http://testserver,http://localhost:3001"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["UPLOAD_DIR"] = __import__("tempfile").mkdtemp(prefix="retailfy-test-uploads-")
os.environ["LLM_PROVIDER"] = "none"  # tests never call a real model; they patch in fakes

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.api.routes.auth import login_limiter, signup_limiter  # noqa: E402
from app.db import get_engine, new_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402

API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def alembic_config() -> Config:
    cfg = Config(os.path.join(API_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(API_DIR, "alembic"))
    cfg.attributes["database_url"] = _test_url
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="session", autouse=True)
def _schema():
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean_tables():
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    login_limiter.reset()
    signup_limiter.reset()
    from app.api.routes.uploads import upload_limiter

    upload_limiter.reset()
    from app.api.routes.chat import burst_limiter, daily_limiter

    burst_limiter.reset()
    daily_limiter.reset()
    from app.api.routes.auth import mail_limiter, mail_total_limiter

    mail_limiter.reset()
    mail_total_limiter.reset()


@pytest.fixture(autouse=True)
def outbox(monkeypatch) -> list[dict]:
    """Emails the app would send, as {to, subject, body}; nothing really goes out in tests."""
    sent: list[dict] = []
    monkeypatch.setattr("app.api.routes.auth.send_mail", lambda to, subject, body: sent.append({"to": to, "subject": subject, "body": body}))
    return sent


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db():
    with new_session() as session:
        yield session


SIGNUP = {
    "shop_name": "Test Kirana",
    "state_code": "27",
    "full_name": "Test Owner",
    "email": "owner@example.com",
    "password": "correct-horse-1",
}


def signup(client: TestClient, **overrides) -> dict:
    res = client.post("/api/auth/signup", json={**SIGNUP, **overrides})
    assert res.status_code == 201, res.text
    return res.json()
