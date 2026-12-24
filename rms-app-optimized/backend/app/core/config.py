"""Application settings (pydantic-settings). Reads env, falls back to rms-app/.env for local dev."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# rms-app/.env  (config.py -> core -> app -> backend -> rms-app)
_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


# Values that appear in this repository, so anyone could sign their own admin token with them.
_PUBLIC_JWT_SECRETS = {"", "dev-only-change-me", "replace-this-before-production"}
_LOCAL_ENVS = {"dev", "test"}
_DEFAULT_COMPANY_NAME = "Your Company Name"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Database (PostgreSQL; app schema) ---
    DATABASE_URL: str
    PG_SCHEMA: str = "public"

    # --- MinIO (single bucket; prefixes for cvs/offers/templates) ---
    MINIO_ENDPOINT: str = ""
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_SECURE: bool = False
    MINIO_BUCKET: str = ""
    # Host the BROWSER uses for download links, when it differs from MINIO_ENDPOINT (in Docker the
    # API talks to "minio:9000", which a browser cannot resolve). Blank = use MINIO_ENDPOINT.
    MINIO_PUBLIC_ENDPOINT: str = ""
    MINIO_PUBLIC_SECURE: bool = False
    MINIO_REGION: str = "us-east-1"  # only used to sign links for MINIO_PUBLIC_ENDPOINT

    # --- AI ---
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = "claude-opus-4-8"

    # --- Branding (UI name lives in frontend/src/brand.ts) ---
    PRODUCT_NAME: str = "Recruitment Hub"

    # --- Hiring company, printed on offer letters. Optional lines are omitted when blank. ---
    COMPANY_NAME: str = _DEFAULT_COMPANY_NAME
    COMPANY_ADDRESS: str = ""
    COMPANY_CONTACT: str = ""
    OFFER_SIGNATORY_NAME: str = ""
    OFFER_SIGNATORY_TITLE: str = "Authorised Signatory"

    # --- Email over SMTP (any provider). Nothing is sent until SMTP_HOST and EMAIL_FROM are set. ---
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_SECURITY: Literal["starttls", "ssl", "none"] = "starttls"  # ssl is usually port 465
    EMAIL_FROM: str = ""  # an address the provider lets you send from
    EMAIL_REPLY_TO: str = ""
    EMAIL_TIMEZONE: str = "UTC"  # interview times in emails, e.g. Asia/Kolkata
    APP_BASE_URL: str = "http://localhost:3000"  # where links in emails point
    PASSWORD_RESET_MINUTES: int = 60  # how long a reset link works
    PASSWORD_RESET_MAX_REQUESTS: int = 3  # emails per address per LOGIN_LOCK_MINUTES

    # --- Auth / app ---
    JWT_SECRET: str = "dev-only-change-me"
    JWT_EXPIRE_MINUTES: int = 480
    LOGIN_MAX_FAILURES: int = 10  # failed sign-ins per email before a temporary lock
    LOGIN_LOCK_MINUTES: int = 15
    CORS_ORIGINS: str = "http://localhost:3000"
    APP_ENV: str = "dev"
    MAX_UPLOAD_MB: int = 10
    AGENT_TIMEOUT_S: int = 60
    AUTO_SCREEN_ON_CREATE: bool = True  # auto-run resume_screening when an application is created
    AUTO_SUMMARIZE_FEEDBACK: bool = True  # auto-run feedback_summarization after feedback is saved
    AUTO_GENERATE_QUESTIONS: bool = True  # pre-generate interview_questions in the background on scheduling

    # --- First admin, created by `python -m app.db.seed` outside dev/test (no demo accounts there) ---
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    @property
    def is_local(self) -> bool:
        return self.APP_ENV.lower() in _LOCAL_ENVS

    @property
    def email_enabled(self) -> bool:
        return bool(self.SMTP_HOST and self.EMAIL_FROM)

    @property
    def sender_name(self) -> str:
        """Who emails are from and signed by."""
        named = self.COMPANY_NAME.strip() not in ("", _DEFAULT_COMPANY_NAME)
        return f"{self.COMPANY_NAME.strip()} Recruitment" if named else self.PRODUCT_NAME

    @property
    def app_url(self) -> str:
        return self.APP_BASE_URL.rstrip("/")

    @field_validator("EMAIL_TIMEZONE")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except Exception as exc:
            raise ValueError(f"EMAIL_TIMEZONE '{value}' is not a time zone name such as Asia/Kolkata") from exc
        return value

    @property
    def has_public_jwt_secret(self) -> bool:
        return self.JWT_SECRET.strip() in _PUBLIC_JWT_SECRETS

    @model_validator(mode="after")
    def _require_private_jwt_secret(self) -> "Settings":
        if not self.is_local and self.has_public_jwt_secret:
            raise ValueError(
                "JWT_SECRET must be set to a private random value when APP_ENV is not dev/test "
                "(e.g. `openssl rand -hex 32`)"
            )
        return self

    @property
    def sync_database_url(self) -> str:
        """psycopg (sync) URL for Alembic; app runtime uses the async DATABASE_URL."""
        return self.DATABASE_URL.replace("+asyncpg", "+psycopg")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> "Settings":
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
