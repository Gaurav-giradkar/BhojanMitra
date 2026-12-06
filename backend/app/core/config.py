from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-driven configuration. Required values have no defaults so missing config fails fast."""

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    app_env: str
    database_url: str
    cors_origins: str
    # Firebase values are optional at boot; readiness reports them until set.
    offer_expiry_minutes: int = 120
    demo_mode_enabled: bool = False
    webhook_cron_secret: str = ""
    firebase_project_id: str = ""
    # Service-account JSON content, supplied through the platform's backend secret store.
    firebase_service_account_json: str = ""
    # Alternative for local development: path to a service-account file kept outside the repository.
    firebase_service_account_file: str = ""
    # Emergent managed object storage (private donation media).
    emergent_llm_key: str = ""
    integration_proxy_url: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
