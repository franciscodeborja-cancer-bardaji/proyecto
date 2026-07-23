import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import httpx

logger = logging.getLogger(__name__)


class AteraAPIError(RuntimeError):
    pass


MAX_PAGES = 100


class AteraClient:
    """Small defensive client for Atera API v3.

    New Atera API tokens use Authorization: Bearer. The legacy X-API-KEY mode is
    kept for older tenants and troubleshooting.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_seconds: int = 20,
        auth_scheme: str = "bearer",
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.auth_scheme = auth_scheme.strip().lower()

    async def get_account(self) -> dict[str, Any]:
        items = await self._get_collection("/account")
        return items[0] if items else {}

    async def get_customers(self) -> list[dict[str, Any]]:
        return await self._get_collection("/customers")

    async def get_agents(self, customer_id: str | None = None) -> list[dict[str, Any]]:
        if customer_id:
            return await self._get_collection(f"/agents/customer/{customer_id}")
        return await self._get_collection("/agents")

    async def get_alerts(
        self,
        alert_status: str = "Open",
        items_in_page: int = 500,
        created_since: datetime | None = None,
    ) -> list[dict[str, Any]]:
        if created_since is not None:
            if created_since.tzinfo is None:
                created_since = created_since.replace(tzinfo=UTC)
            else:
                created_since = created_since.astimezone(UTC)
        items = await self._get_collection(
            f"/alerts?alertStatus={alert_status}&itemsInPage={items_in_page}",
            created_since=created_since,
        )
        normalized_status = alert_status.strip().lower()
        for item in items:
            item.setdefault("_atera_query_status", normalized_status)
        return items

    async def get_available_patches(self, device_guid: str) -> list[dict[str, Any]]:
        payload = await self._get_payload(f"/agents/{device_guid}/available-patches")
        if not isinstance(payload, dict):
            return []
        updates = payload.get("availableUpdates")
        if not isinstance(updates, list):
            return []
        return [item for item in updates if isinstance(item, dict)]

    async def _get_collection(
        self,
        endpoint: str,
        *,
        created_since: datetime | None = None,
    ) -> list[dict[str, Any]]:
        url = f"{self.base_url}{endpoint}"
        all_items: list[dict[str, Any]] = []
        page = 1
        logger.info("Calling Atera endpoint: %s", endpoint)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                while url:
                    if page > MAX_PAGES:
                        raise AteraAPIError(
                            f"Atera superó el límite de {MAX_PAGES} páginas en {endpoint}"
                        )
                    response = await client.get(url, headers=self._headers())
                    logger.info(
                        "Atera endpoint %s page %s returned status %s",
                        endpoint,
                        page,
                        response.status_code,
                    )
                    response.raise_for_status()
                    payload = response.json()
                    page_items = _extract_items(payload)
                    if created_since is None:
                        all_items.extend(page_items)
                    else:
                        dated_items = [
                            (item, _alert_created_at(item))
                            for item in page_items
                        ]
                        all_items.extend(
                            item
                            for item, created_at in dated_items
                            if created_at is None or created_at >= created_since
                        )
                        known_dates = [created_at for _, created_at in dated_items if created_at]
                        # Atera devuelve las alertas de la mas reciente a la mas antigua.
                        # Cuando una pagina completa queda antes del corte, las siguientes
                        # paginas tambien quedan fuera del historico solicitado.
                        if known_dates and all(created_at < created_since for created_at in known_dates):
                            break
                    url = _next_link(payload, self.base_url)
                    page += 1
            return all_items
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

    async def _get_payload(self, endpoint: str) -> Any:
        url = f"{self.base_url}{endpoint}"
        logger.info("Calling Atera endpoint: %s", endpoint)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.get(url, headers=self._headers())
                logger.info(
                    "Atera endpoint %s returned status %s",
                    endpoint,
                    response.status_code,
                )
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            logger.error(
                "Atera HTTP error on %s: status=%s body=%s",
                endpoint,
                exc.response.status_code,
                exc.response.text[:300],
            )
            raise AteraAPIError(f"Atera devolvio HTTP {exc.response.status_code} en {endpoint}") from exc
        except httpx.HTTPError as exc:
            logger.error("Atera network error on %s: %s", endpoint, exc)
            raise AteraAPIError(f"No se pudo conectar con Atera en {endpoint}: {exc}") from exc
        except ValueError as exc:
            logger.error("Atera invalid JSON on %s: %s", endpoint, exc)
            raise AteraAPIError(f"Atera devolvio JSON no valido en {endpoint}") from exc

    def _headers(self) -> dict[str, str]:
        if self.auth_scheme in {"x-api-key", "x_api_key", "legacy"}:
            return {
                "Accept": "application/json",
                "X-API-KEY": self.api_key,
            }
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "value", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if any(
            key in payload
            for key in (
                "id",
                "Id",
                "accountId",
                "AccountID",
                "customerId",
                "CustomerID",
                "AgentID",
            )
        ):
            return [payload]
    return []


def _next_link(payload: Any, base_url: str) -> str | None:
    if not isinstance(payload, dict):
        return None

    next_link = payload.get("nextLink") or payload.get("next") or payload.get("NextLink")
    if not isinstance(next_link, str) or not next_link:
        return None
    if next_link.startswith("http://") or next_link.startswith("https://"):
        return next_link
    return urljoin(f"{base_url}/", next_link.lstrip("/"))


def _alert_created_at(item: dict[str, Any]) -> datetime | None:
    value = item.get("Created") or item.get("created") or item.get("CreatedAt") or item.get("createdAt")
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
