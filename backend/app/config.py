from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://laufzeiten:laufzeiten@localhost:5432/laufzeiten"
    redis_url: str = "redis://localhost:6379/0"

    # Komma-getrennte, urlsafe-base64-kodierte 32-Byte-Schlüssel. Der erste verschlüsselt,
    # alle werden zum Entschlüsseln probiert (Schlüsselrotation).
    token_encryption_keys: str = Field(default="", alias="TOKEN_ENCRYPTION_KEY")

    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict"] = "lax"
    session_cookie_name: str = "session"
    session_ttl_hours: int = 24 * 7
    allowed_origins: str = "http://localhost:5173,http://localhost:8000"

    max_fit_upload_bytes: int = 10 * 1024 * 1024
    mfa_ttl_minutes: int = 10
    sync_max_new_activities: int = 100
    sync_request_delay_seconds: float = 1.0
    provider_retry_attempts: int = 3
    provider_retry_base_seconds: float = 2.0
    rate_limit_enabled: bool = True

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def effective_cookie_secure(self) -> bool:
        return self.is_production if self.cookie_secure is None else self.cookie_secure

    @property
    def origins(self) -> set[str]:
        return {o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()}

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.is_production:
            if not self.token_encryption_keys:
                raise ValueError("TOKEN_ENCRYPTION_KEY muss in Produktion gesetzt sein.")
            if not self.effective_cookie_secure:
                raise ValueError("COOKIE_SECURE darf in Produktion nicht deaktiviert sein.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
