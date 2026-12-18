from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    firebase_service_account_base64: str = ""
    firebase_service_account_file: str = ""
    firebase_project_id: str = ""
    port: int = 10000
    log_level: str = "INFO"
    rate_limit_per_minute: int = 120
    keepalive_url: str = ""
    render_external_url: str = ""
    keepalive_interval_seconds: float = Field(default=5.0, gt=0)
    cors_allowed_origins: str = "*"
    kite_mcp_url: str = "https://mcp.kite.trade/mcp"
    kite_mcp_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
