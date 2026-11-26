import pytest

from app.config import Settings


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+pg8000://u:p@h/db", "postgresql+pg8000://u:p@h/db"),
    ],
)
def test_database_url_driver_is_added(given, expected):
    assert Settings(database_url=given).database_url == expected


def test_production_refuses_default_jwt_secret():
    with pytest.raises(ValueError):
        Settings(environment="prod")
    assert Settings(environment="prod", jwt_secret="x" * 40).environment == "prod"


def test_list_settings_from_comma_separated_env(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example, https://b.example/")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "m1, m2")
    s = Settings()
    assert s.allowed_origins == ["https://a.example", "https://b.example"]
    assert s.gemini_fallback_models == ["m1", "m2"]
