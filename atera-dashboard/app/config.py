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
    atera_auth_scheme: str = Field(default="bearer", alias="ATERA_AUTH_SCHEME")
    atera_customer_ids: str = Field(
        default="122,182,103,99,177,233,240,41,245",
        alias="ATERA_CUSTOMER_IDS",
    )
    use_mock_data: bool = Field(default=True, alias="USE_MOCK_DATA")
    request_timeout_seconds: int = Field(default=20, alias="REQUEST_TIMEOUT_SECONDS")
    resolved_alert_lookback_days: int = Field(
        default=45,
        alias="ATERA_RESOLVED_ALERT_LOOKBACK_DAYS",
        ge=1,
        le=180,
    )
    database_url: str = Field(
        default="sqlite:///./data/atera_dashboard.sqlite", alias="DATABASE_URL"
    )
    backup_dir: str = Field(default="data/backups", alias="BACKUP_DIR")
    backup_retention_days: int = Field(default=30, alias="BACKUP_RETENTION_DAYS")
    sync_stale_after_minutes: int = Field(default=180, alias="SYNC_STALE_AFTER_MINUTES")
    monthly_report_template: str = Field(
        default=str(PROJECT_ROOT / "empresa.mes.202X.docx"),
        alias="MONTHLY_REPORT_TEMPLATE",
    )
    monthly_reports_dir: str = Field(default="data/reports", alias="MONTHLY_REPORTS_DIR")
    pending_reboot_ingest_token: str = Field(
        default="",
        alias="PENDING_REBOOT_INGEST_TOKEN",
    )
    aikit_api_key: str | None = Field(default=None, alias="AIKIT_API_KEY")
    aikit_base_url: str = Field(
        default="https://cms.aikit.es",
        alias="AIKIT_BASE_URL",
    )
    aikit_model: str = Field(default="aikit/expert", alias="AIKIT_MODEL")
    aikit_timeout_seconds: float = Field(
        default=90,
        alias="AIKIT_TIMEOUT_SECONDS",
        gt=0,
        le=120,
    )
    aikit_max_tokens: int = Field(
        default=8_000,
        alias="AIKIT_MAX_TOKENS",
        ge=100,
        le=16_000,
    )
    aikit_temperature: float = Field(
        default=0.2,
        alias="AIKIT_TEMPERATURE",
        ge=0,
        le=2,
    )
    aikit_max_retries: int = Field(
        default=2,
        alias="AIKIT_MAX_RETRIES",
        ge=0,
        le=5,
    )

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def monitored_customer_ids(self) -> set[str]:
        return {
            customer_id.strip()
            for customer_id in self.atera_customer_ids.split(",")
            if customer_id.strip()
        }

    @property
    def monthly_report_template_path(self) -> Path:
        path = Path(self.monthly_report_template)
        resolved = path if path.is_absolute() else PROJECT_ROOT / path

        # Hasta julio de 2026 la ruta recomendada apuntaba al directorio padre.
        # Conservamos esa configuración para que un .env antiguo siga funcionando
        # después de trasladar la plantilla al interior del proyecto.
        legacy_path = PROJECT_ROOT.parent / "empresa.mes.202X.docx"
        bundled_path = PROJECT_ROOT / "empresa.mes.202X.docx"
        if (
            not resolved.exists()
            and resolved.resolve() == legacy_path.resolve()
            and bundled_path.exists()
        ):
            return bundled_path

        return resolved

    @property
    def monthly_reports_path(self) -> Path:
        path = Path(self.monthly_reports_dir)
        return path if path.is_absolute() else PROJECT_ROOT / path

@lru_cache
def get_settings() -> Settings:
    return Settings()
