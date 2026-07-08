import asyncio
import sys
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.services.atera_client import AteraAPIError, AteraClient


class ScriptSettings(BaseSettings):
    atera_api_key: str | None = Field(default=None, alias="ATERA_API_KEY")
    atera_base_url: str = Field(default="https://app.atera.com/api/v3", alias="ATERA_BASE_URL")
    request_timeout_seconds: int = Field(default=20, alias="REQUEST_TIMEOUT_SECONDS")

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


async def main() -> None:
    settings = ScriptSettings()
    if not settings.atera_api_key:
        print("No hay ATERA_API_KEY configurada. No se puede probar API real.")
        return

    client = AteraClient(
        api_key=settings.atera_api_key,
        base_url=settings.atera_base_url,
        timeout_seconds=settings.request_timeout_seconds,
    )

    try:
        customers = await client.get_customers()
        agents = await client.get_agents()
        alerts = await client.get_alerts()
    except AteraAPIError as exc:
        print(f"Error consultando Atera: {exc}")
        return

    print(f"Clientes encontrados: {len(customers)}")
    print(f"Agentes encontrados: {len(agents)}")
    print(f"Alertas encontradas: {len(alerts)}")
    print()

    _print_fields("cliente", customers)
    _print_fields("agente", agents)
    _print_fields("alerta", alerts)
    print()
    _print_sample("cliente", customers)
    _print_sample("agente", agents)
    _print_sample("alerta", alerts)


def _print_fields(label: str, rows: list[dict[str, Any]]) -> None:
    print(f"Campos detectados en {label}:")
    if not rows:
        print("- No hay datos")
        return

    fields = sorted({key for row in rows[:10] for key in row.keys()})
    for field in fields[:40]:
        print(f"- {field}")
    if len(fields) > 40:
        print(f"- ... {len(fields) - 40} campos más")
    print()


def _print_sample(label: str, rows: list[dict[str, Any]]) -> None:
    print(f"Muestra segura de {label}:")
    if not rows:
        print("- No hay datos")
        return

    sample = rows[0]
    redacted = {
        key: _safe_value(key, value)
        for key, value in list(sample.items())[:12]
    }
    for key, value in redacted.items():
        print(f"- {key}: {value}")
    print()


def _safe_value(key: str, value: Any) -> str:
    lowered = key.lower()
    if any(marker in lowered for marker in ("key", "token", "secret", "password")):
        return "[oculto]"
    text = str(value)
    if len(text) > 100:
        return f"{text[:100]}..."
    return text


if __name__ == "__main__":
    asyncio.run(main())
