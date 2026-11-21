from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DIALOGIX_", env_file=("../.env", ".env"), extra="ignore")
    env: str = "development"
    database_url: str = "sqlite:///./dialogix.db"
    cors_origins: str = "http://localhost:3000"
    seed_demo: bool = True
    mock_ai: bool = True
    telegram_enabled: bool = False
    auth_secret: str = "development-only-change-me-before-production"
    access_token_minutes: int = 720
    seed_admin_email: str = "admin@datawizable.com"
    seed_admin_password: str = "ChangeMe-Dialogix-2026!"
    seed_customer_email: str = "owner@dialogix.local"
    seed_customer_password: str = "ChangeMe-Customer-2026!"
    telegram_api_id: str | None = None
    telegram_api_hash: str | None = None
    telegram_session_key: str | None = None
    resend_api_key: str | None = Field(default=None, validation_alias="RESEND_API_KEY")
    resend_from_email: str = "Dialogix <onboarding@resend.dev>"
    verification_code_minutes: int = 10
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openai_model: str = "gpt-6.2-astra"
    openai_max_output_tokens: int = 320
    paystack_secret_key: str | None = Field(default=None, validation_alias="PAYSTACK_SECRET_KEY")
    paystack_public_key: str | None = Field(default=None, validation_alias="PAYSTACK_PUBLIC_KEY")
    paystack_webhook_secret: str | None = Field(default=None, validation_alias="PAYSTACK_WEBHOOK_SECRET")
    public_web_url: str = "http://localhost:3073"
    admin_notification_email: str | None = None
    admin_otp_minutes: int = 10
    session_cookie_secure: bool = False
    max_request_bytes: int = 2_000_000
    trust_proxy_headers: bool = False
    allowed_hosts: str = "localhost,127.0.0.1,dialogix-api"
    operational_log_retention_days: int = 90

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def validate_production_settings() -> None:
    if settings.env.lower() != "production": return
    problems = []
    if settings.database_url.startswith("sqlite"): problems.append("PostgreSQL is required in production")
    if settings.auth_secret == "development-only-change-me-before-production" or len(settings.auth_secret) < 32: problems.append("DIALOGIX_AUTH_SECRET must be a strong production secret")
    if settings.seed_demo: problems.append("DIALOGIX_SEED_DEMO must be false")
    if settings.mock_ai: problems.append("DIALOGIX_MOCK_AI must be false")
    if not settings.session_cookie_secure: problems.append("DIALOGIX_SESSION_COOKIE_SECURE must be true")
    if any("localhost" in origin for origin in settings.cors_origin_list): problems.append("Production CORS cannot contain localhost")
    if not settings.allowed_host_list or "*" in settings.allowed_host_list: problems.append("DIALOGIX_ALLOWED_HOSTS must explicitly list production hosts")
    if problems: raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))

