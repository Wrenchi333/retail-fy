from functools import lru_cache
from typing import Annotated, Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Display name. The web app has its own APP_NAME constant in web/src/lib/brand.ts.
    app_name: str = "Retail-FY"
    environment: Literal["dev", "test", "prod"] = "dev"

    database_url: str = "postgresql+psycopg://retailfy:retailfy@localhost:5433/retailfy"
    test_database_url: str | None = None

    jwt_secret: SecretStr = SecretStr(DEV_JWT_SECRET)
    jwt_expire_minutes: int = 60 * 24 * 7
    cookie_name: str = "rfy_session"
    cookie_secure: bool = False
    # Origins allowed to make state-changing requests (CSRF guard).
    allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:3001", "http://localhost:3000"]

    # Public address of the web app, for links in emails.
    app_url: str = "http://localhost:3001"
    # Email over SMTP (app/core/mail.py). Empty SMTP_HOST: emails aren't sent (in dev they're logged instead).
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    mail_from: str | None = None  # e.g. "Retail-FY <no-reply@example.com>"; defaults to SMTP_USER

    storage_backend: Literal["local", "s3"] = "local"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 20
    s3_endpoint_url: str | None = None
    s3_bucket: str = "retailfy-uploads"
    s3_access_key: str | None = None
    s3_secret_key: SecretStr | None = None
    s3_region: str = "us-east-1"

    # gemini | none. Model and key come from the environment only.
    llm_provider: str = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    # Tried in order when the main model is overloaded or rate-limited (comma-separated in env).
    gemini_fallback_models: Annotated[list[str], NoDecode] = []
    # Reasoning effort for invoice reading: low is fast and accurate enough; empty = the model's default.
    gemini_thinking_level: str | None = "low"
    # Embedding model for the GST document search (RAG); vectors are cut to 768 numbers.
    gemini_embed_model: str = "gemini-embedding-001"
    # Tesseract OCR fallback: path to the binary if it isn't on PATH; OCR photos first and send text (cheaper).
    tesseract_cmd: str | None = None
    ocr_first: bool = False
    max_files_per_upload: int = 10

    @field_validator("database_url", "test_database_url", mode="before")
    @classmethod
    def _driver(cls, raw):
        """Hosting platforms hand out postgres:// URLs; SQLAlchemy needs the driver named."""
        if isinstance(raw, str):
            for prefix in ("postgres://", "postgresql://"):
                if raw.startswith(prefix):
                    return "postgresql+psycopg://" + raw[len(prefix):]
        return raw

    @field_validator("gemini_fallback_models", mode="before")
    @classmethod
    def _split_models(cls, raw):
        if isinstance(raw, str):
            return [m.strip() for m in raw.split(",") if m.strip()]
        return raw

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, raw):
        if isinstance(raw, str):
            return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
        return raw

    @model_validator(mode="after")
    def _prod_guard(self):
        if self.environment == "prod":
            secret = self.jwt_secret.get_secret_value()
            if secret == DEV_JWT_SECRET or len(secret) < 32:
                raise ValueError("JWT_SECRET must be set to a random value of 32+ characters in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production (the site must be served over HTTPS)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
