import asyncio
import base64
import json
import sys
from datetime import UTC, datetime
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
    atera_auth_scheme: str = Field(default="bearer", alias="ATERA_AUTH_SCHEME")
    atera_customer_ids: str = Field(
        default="122,182,103,99,177,233,240,41,245",
        alias="ATERA_CUSTOMER_IDS",
    )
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

    _print_token_diagnostics(settings.atera_api_key)

    client = AteraClient(
        api_key=settings.atera_api_key,
        base_url=settings.atera_base_url,
        timeout_seconds=settings.request_timeout_seconds,
        auth_scheme=settings.atera_auth_scheme,
    )

    try:
        account = await client.get_account()
        customers = await client.get_customers()
        agents = []
        for customer_id in _parse_customer_ids(settings.atera_customer_ids):
            agents.extend(await client.get_agents(customer_id=customer_id))
        alerts = await client.get_alerts()
    except AteraAPIError as exc:
        print(f"Error consultando Atera: {exc}")
        print("Diagnóstico probable:")
        print("- Si todos los endpoints devuelven 401, revisa que la API key esté activa y tenga permisos de lectura.")
        print("- Confirma que la clave pertenece al tenant correcto y que no se ha copiado desde una sesión distinta.")
        print("- Si el token muestra permisos vacíos, genera una nueva API key con acceso a customers, agents y alerts.")
        print("- Con tokens nuevos, usa ATERA_AUTH_SCHEME=bearer. Para tokens antiguos, prueba ATERA_AUTH_SCHEME=x-api-key.")
        return

    print(f"Account disponible: {'sí' if account else 'sin datos'}")
    print(f"Clientes encontrados: {len(customers)}")
    print(f"Agentes encontrados: {len(agents)}")
    print(f"Alertas encontradas: {len(alerts)}")
    print()

    _print_fields("cliente", customers)
    _print_fields("agente", agents)
    _print_fields("alerta", alerts)
    _print_fields("account", [account] if account else [])
    print()
    _print_sample("account", [account] if account else [])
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


def _print_token_diagnostics(api_key: str) -> None:
    parts = api_key.split(".")
    if len(parts) != 3:
        print("Formato de API key: no parece JWT.")
        print()
        return

    try:
        payload_part = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_part.encode("utf-8")))
    except (ValueError, json.JSONDecodeError):
        print("Formato de API key: JWT, pero no se pudo leer el payload.")
        print()
        return

    print("Diagnóstico de API key:")
    print(f"- issuer: {payload.get('iss', 'no disponible')}")
    print(f"- audience: {payload.get('aud', 'no disponible')}")
    _print_timestamp("issued_at", payload.get("iat"))
    _print_timestamp("expires_at", payload.get("exp"))
    print(f"- apiPermissions vacío: {_is_blank(payload.get('apiPermissions'))}")
    print(f"- accessList vacío: {_is_blank(payload.get('accessList'))}")
    print()


def _print_timestamp(label: str, value: Any) -> None:
    try:
        parsed = datetime.fromtimestamp(int(value), tz=UTC).astimezone()
        print(f"- {label}: {parsed.isoformat(timespec='seconds')}")
    except (TypeError, ValueError):
        print(f"- {label}: no disponible")


def _is_blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def _parse_customer_ids(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


if __name__ == "__main__":
    asyncio.run(main())
