from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mcp_api_key: str = ""
    oauth_client_id: str = "chatgpt-mcp"
    oauth_client_secret: str = ""
    oauth_allowed_redirect_uri: str = (
        "https://chatgpt.com/connector/oauth/callback"
    )
    firebase_service_account_base64: str = ""
    firebase_service_account_file: str = ""
    firebase_project_id: str = ""
    port: int = 10000
    log_level: str = "INFO"
    rate_limit_per_minute: int = 120
    mcp_allowed_hosts: str = "localhost,127.0.0.1,localhost:*,127.0.0.1:*"
    keepalive_url: str = ""
    render_external_url: str = ""
    keepalive_interval_seconds: float = Field(default=5.0, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
