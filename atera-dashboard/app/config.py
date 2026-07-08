from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    atera_api_key: str | None = Field(default=None, alias="ATERA_API_KEY")
    atera_base_url: str = Field(
        default="https://app.atera.com/api/v3", alias="ATERA_BASE_URL"
    )
    use_mock_data: bool = Field(default=True, alias="USE_MOCK_DATA")
    request_timeout_seconds: int = Field(default=20, alias="REQUEST_TIMEOUT_SECONDS")

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
