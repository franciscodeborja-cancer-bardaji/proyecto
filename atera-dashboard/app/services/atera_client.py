import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class AteraAPIError(RuntimeError):
    pass


class AteraClient:
    """Small defensive client for Atera API v3.

    Atera commonly uses the X-API-KEY header. If the tenant requires a different
    header, adjust _headers() without touching the rest of the app.
    """

    def __init__(self, api_key: str, base_url: str, timeout_seconds: int = 20) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    async def get_customers(self) -> list[dict[str, Any]]:
        return await self._get_collection("/customers")

    async def get_agents(self) -> list[dict[str, Any]]:
        return await self._get_collection("/agents")

    async def get_alerts(self) -> list[dict[str, Any]]:
        return await self._get_collection("/alerts")

    async def _get_collection(self, endpoint: str) -> list[dict[str, Any]]:
        url = f"{self.base_url}{endpoint}"
        logger.info("Calling Atera endpoint: %s", endpoint)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.get(url, headers=self._headers())
            logger.info("Atera endpoint %s returned status %s", endpoint, response.status_code)
            response.raise_for_status()
            return _extract_items(response.json())
        except httpx.HTTPStatusError as exc:
            logger.error(
                "Atera HTTP error on %s: status=%s body=%s",
                endpoint,
                exc.response.status_code,
                exc.response.text[:300],
            )
            raise AteraAPIError(f"Atera devolvió HTTP {exc.response.status_code} en {endpoint}") from exc
        except httpx.HTTPError as exc:
            logger.error("Atera network error on %s: %s", endpoint, exc)
            raise AteraAPIError(f"No se pudo conectar con Atera en {endpoint}: {exc}") from exc
        except ValueError as exc:
            logger.error("Atera invalid JSON on %s: %s", endpoint, exc)
            raise AteraAPIError(f"Atera devolvió JSON no válido en {endpoint}") from exc

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "X-API-KEY": self.api_key,
        }


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "value", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if any(key in payload for key in ("id", "customerId", "CustomerID", "AgentID")):
            return [payload]
    return []

