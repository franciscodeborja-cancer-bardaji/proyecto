import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import Settings
from app.schemas import Alert, AlertStatus, Company, DashboardData, Device, DevicePatch, Severity
from app.services.atera_client import AteraAPIError, AteraClient
from app.services.mock_data import get_mock_dashboard_data
from app.services.scoring import (
    calculate_priority_score,
    has_affected_servers,
    status_from_score,
)


logger = logging.getLogger(__name__)
PATCH_CACHE_TTL_SECONDS = 600
_PATCH_CACHE: dict[str, tuple[datetime, list[dict[str, Any]]]] = {}


async def get_dashboard_data(settings: Settings) -> DashboardData:
    if settings.use_mock_data:
        return get_mock_dashboard_data()

    if not settings.atera_api_key:
        data = get_mock_dashboard_data()
        data.source = "atera_fallback"
        data.warning = "No hay ATERA_API_KEY configurada. Se muestran datos simulados."
        return data

    client = AteraClient(
        api_key=settings.atera_api_key,
        base_url=settings.atera_base_url,
        timeout_seconds=settings.request_timeout_seconds,
        auth_scheme=settings.atera_auth_scheme,
    )

    try:
        customers = await client.get_customers()
        if settings.monitored_customer_ids:
            agents = []
            for customer_id in settings.monitored_customer_ids:
                agents.extend(await client.get_agents(customer_id=customer_id))
        else:
            agents = await client.get_agents()
        patches_by_device_guid, complete_patch_device_guids = await _get_available_patches_by_device(
            client, agents
        )
        open_alerts = await client.get_alerts(alert_status="Open")
        history_warning = None
        try:
            resolved_alerts = await client.get_alerts(
                alert_status="Resolved",
                created_since=datetime.now(UTC)
                - timedelta(days=settings.resolved_alert_lookback_days),
            )
        except AteraAPIError as exc:
            logger.warning("No se pudo actualizar el historico de alertas resueltas: %s", exc)
            resolved_alerts = []
            history_warning = (
                "No se pudo actualizar el historico de alertas resueltas; "
                "las alertas abiertas y el resto de datos si se han sincronizado."
            )
        alerts = _deduplicate_alerts([*open_alerts, *resolved_alerts])
        data = _map_atera_data(
            customers,
            agents,
            alerts,
            patches_by_device_guid,
            complete_patch_device_guids,
            settings.monitored_customer_ids,
        )
        data.warning = history_warning
        return data
    except AteraAPIError as exc:
        data = get_mock_dashboard_data()
        data.source = "atera_fallback"
        data.warning = f"No se pudo cargar Atera ({exc}). Se muestran datos simulados."
        return data


async def _get_available_patches_by_device(
    client: AteraClient,
    agents: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
    semaphore = asyncio.Semaphore(8)

    async def patches_for_agent(
        agent: dict[str, Any],
    ) -> tuple[str, list[dict[str, Any]], bool] | None:
        device_guid = _as_str(_pick(agent, "DeviceGuid", "deviceGuid", "DeviceGUID", "deviceGUID"))
        if not device_guid:
            return None
        now = datetime.now(UTC)
        cached = _PATCH_CACHE.get(device_guid)
        if cached and (now - cached[0]).total_seconds() < PATCH_CACHE_TTL_SECONDS:
            return device_guid, cached[1], True
        try:
            async with semaphore:
                patches = await client.get_available_patches(device_guid)
        except AteraAPIError as exc:
            agent_name = _as_str(_pick(agent, "MachineName", "AgentName", "Name")) or device_guid
            logger.warning("No se pudieron cargar parches de %s: %s", agent_name, exc)
            if cached:
                return device_guid, cached[1], True
            return device_guid, [], False
        _PATCH_CACHE[device_guid] = (datetime.now(UTC), patches)
        return device_guid, patches, True

    results = await asyncio.gather(*(patches_for_agent(agent) for agent in agents))
    valid_results = [item for item in results if item is not None]
    return (
        {item[0]: item[1] for item in valid_results},
        {item[0] for item in valid_results if item[2]},
    )


def _map_atera_data(
    customers: list[dict[str, Any]],
    agents: list[dict[str, Any]],
    raw_alerts: list[dict[str, Any]],
    patches_by_device_guid: dict[str, list[dict[str, Any]]] | None = None,
    complete_patch_device_guids: set[str] | None = None,
    monitored_customer_ids: set[str] | None = None,
) -> DashboardData:
    now = datetime.now(UTC)
    monitored_customer_ids = monitored_customer_ids or set()
    customer_names = {
        _as_str(_pick(customer, "CustomerID", "customerId", "id", "Id")): _as_str(
            _pick(customer, "CustomerName", "customerName", "name", "Name")
        )
        for customer in customers
    }
    customer_names = {key: value for key, value in customer_names.items() if key and value}
    if monitored_customer_ids:
        customer_names = {
            customer_id: name
            for customer_id, name in customer_names.items()
            if customer_id in monitored_customer_ids
        }

    patches_by_device_guid = patches_by_device_guid or {}
    complete_patch_device_guids = complete_patch_device_guids or set()
    patch_counts = {device_guid: len(items) for device_guid, items in patches_by_device_guid.items()}
    agent_device_pairs = [
        (agent, _map_device(agent, customer_names, patch_counts)) for agent in agents
    ]
    if monitored_customer_ids:
        agent_device_pairs = [
            pair for pair in agent_device_pairs if pair[1].company_id in monitored_customer_ids
        ]
    devices = [device for _, device in agent_device_pairs]
    device_by_guid = {
        device_guid: device
        for agent, device in agent_device_pairs
        if (device_guid := _as_str(_pick(agent, "DeviceGuid", "deviceGuid", "DeviceGUID", "deviceGUID")))
    }
    patches = [
        _map_patch(raw_patch, device)
        for device_guid, raw_patches in patches_by_device_guid.items()
        if (device := device_by_guid.get(device_guid)) is not None
        for raw_patch in raw_patches
    ]
    patches_synced_device_ids = sorted(
        device_by_guid[device_guid].id
        for device_guid in complete_patch_device_guids
        if device_guid in device_by_guid
    )
    device_by_id = {device.id: device for device in devices}
    device_by_name = {device.name: device for device in devices}
    alerts = [
        _map_alert(
            alert,
            customer_names,
            device_by_id,
            device_by_name,
            index,
            default_status="open",
        )
        for index, alert in enumerate(raw_alerts, start=1)
    ]
    if monitored_customer_ids:
        alerts = [alert for alert in alerts if alert.company_id in monitored_customer_ids]

    all_company_ids = set(customer_names)
    all_company_ids.update(device.company_id for device in devices)
    all_company_ids.update(alert.company_id for alert in alerts)

    companies: list[Company] = []
    for company_id in sorted(all_company_ids):
        company_devices = [device for device in devices if device.company_id == company_id]
        company_alerts = [alert for alert in alerts if alert.company_id == company_id]
        open_alerts = [alert for alert in company_alerts if alert.status == "open"]
        affected_device_ids = {alert.device_id or alert.device_name for alert in open_alerts}

        for device in company_devices:
            device_alerts = [
                alert for alert in open_alerts if alert.device_id == device.id or alert.device_name == device.name
            ]
            device.open_alerts = len(device_alerts)
            device.critical_alerts = _count_severity(device_alerts, "critical")
            device.high_alerts = _count_severity(device_alerts, "high")
            device.medium_alerts = _count_severity(device_alerts, "medium")
            device.low_alerts = _count_severity(device_alerts, "low")
            latest_device_alert = max(device_alerts, key=lambda alert: alert.created_at, default=None)
            device.last_alert_text = latest_device_alert.title if latest_device_alert else None

        pending_patches = sum(device.pending_patches for device in company_devices)
        pending_reboots = (
            sum(1 for device in company_devices if device.pending_reboot)
            if any(device.pending_reboot is not None for device in company_devices)
            else None
        )
        latest_alert = max(company_alerts, key=lambda alert: alert.created_at, default=None)
        critical_alerts = _count_severity(open_alerts, "critical")
        high_alerts = _count_severity(open_alerts, "high")
        medium_alerts = _count_severity(open_alerts, "medium")
        low_alerts = _count_severity(open_alerts, "low")
        score = calculate_priority_score(
            critical_alerts,
            high_alerts,
            medium_alerts,
            low_alerts,
            pending_reboots or 0,
            pending_patches,
            has_affected_servers(company_devices),
        )
        companies.append(
            Company(
                id=company_id,
                name=customer_names.get(company_id) or f"Cliente {company_id}",
                status=status_from_score(score),
                open_alerts=len(open_alerts),
                critical_alerts=critical_alerts,
                high_alerts=high_alerts,
                medium_alerts=medium_alerts,
                low_alerts=low_alerts,
                affected_devices=len(affected_device_ids),
                pending_patches=pending_patches,
                pending_reboots=pending_reboots,
                last_alert_text=latest_alert.title if latest_alert else None,
                last_alert_minutes_ago=_minutes_ago(latest_alert.created_at, now) if latest_alert else None,
                last_alert_age_text=_age_text(_minutes_ago(latest_alert.created_at, now)) if latest_alert else None,
                priority_score=score,
            )
        )

    return DashboardData(
        companies=sorted(companies, key=lambda company: company.priority_score, reverse=True),
        devices=devices,
        alerts=sorted(alerts, key=lambda alert: alert.created_at, reverse=True),
        patches=patches,
        patches_synced_device_ids=patches_synced_device_ids,
        source="atera",
    )


def _deduplicate_alerts(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one record per Atera alert ID, preferring the resolved representation."""
    by_id: dict[str, dict[str, Any]] = {}
    without_id: list[dict[str, Any]] = []
    for alert in alerts:
        alert_id = _as_str(_pick(alert, "AlertID", "alertId", "id", "Id"))
        if not alert_id:
            without_id.append(alert)
            continue
        current = by_id.get(alert_id)
        if current is None or alert.get("_atera_query_status") == "resolved":
            by_id[alert_id] = alert
    return [*by_id.values(), *without_id]


def _map_device(
    agent: dict[str, Any],
    customer_names: dict[str, str],
    patch_counts: dict[str, int],
) -> Device:
    company_id = _as_str(_pick(agent, "CustomerID", "customerId", "customer_id", "ClientID")) or "unknown"
    name = _as_str(_pick(agent, "MachineName", "DeviceName", "ComputerName", "Name", "name")) or "Equipo sin nombre"
    os_name = _as_str(_pick(agent, "OS", "OperatingSystem", "os", "operatingSystem")) or None
    memory_raw = _pick(agent, "Memory", "memory")
    device_type = _detect_device_type(name, os_name, _as_str(_pick(agent, "MachineType", "DeviceType", "type")))
    device_guid = _as_str(_pick(agent, "DeviceGuid", "deviceGuid", "DeviceGUID", "deviceGUID"))
    return Device(
        id=_as_str(_pick(agent, "AgentID", "AgentId", "agentId", "id", "Id")) or name,
        company_id=company_id,
        name=name,
        device_type=device_type,
        os=os_name,
        ip=_as_str(_pick(agent, "IPAddress", "IpAddress", "ip", "LocalIP")) or None,
        last_seen=_as_str(_pick(agent, "LastSeen", "lastSeen", "LastLogin", "OnlineSince")) or None,
        status=_detect_device_status(agent),
        pending_patches=patch_counts.get(device_guid, 0),
        pending_reboot=_detect_pending_reboot(agent),
        last_reboot=_as_str(_pick(agent, "LastRebootTime", "lastRebootTime")) or None,
        os_version=_as_str(_pick(agent, "OSVersion", "osVersion")) or None,
        os_build=_as_str(_pick(agent, "OSBuild", "osBuild")) or None,
        processor=_as_str(_pick(agent, "Processor", "processor")) or None,
        memory_mb=_as_int(memory_raw) if memory_raw is not None else None,
    )


def _map_patch(raw_patch: dict[str, Any], device: Device) -> DevicePatch:
    return DevicePatch(
        company_id=device.company_id,
        device_id=device.id,
        device_name=device.name,
        name=_as_str(_pick(raw_patch, "name", "Name", "title", "Title"))
        or "Actualización sin nombre",
        kb_id=_as_str(_pick(raw_patch, "kbId", "KBID", "kb", "KB")) or None,
        patch_class=_as_str(_pick(raw_patch, "class", "Class", "classification")) or None,
        provider_status=_as_str(_pick(raw_patch, "status", "Status")) or "unknown",
        raw=raw_patch,
    )


def _map_alert(
    alert: dict[str, Any],
    customer_names: dict[str, str],
    device_by_id: dict[str, Device],
    device_by_name: dict[str, Device],
    index: int,
    default_status: str = "unknown",
) -> Alert:
    device_id = _as_str(_pick(alert, "AgentID", "AgentId", "agentId", "DeviceGuid", "deviceId", "device_id")) or None
    device_name = _as_str(_pick(alert, "DeviceName", "deviceName", "MachineName", "ComputerName", "name"))
    device = device_by_id.get(device_id or "") or device_by_name.get(device_name)
    company_id = (
        _as_str(_pick(alert, "CustomerID", "customerId", "customer_id", "ClientID"))
        or (device.company_id if device else "")
        or "unknown"
    )
    company_name = (
        _as_str(_pick(alert, "CustomerName", "customerName", "companyName"))
        or customer_names.get(company_id)
        or f"Cliente {company_id}"
    )
    if not device_name and device:
        device_name = device.name
    raw_status = _as_str(_pick(alert, "Status", "status", "AlertStatus", "alertStatus", "State", "state"))
    query_status = _as_str(alert.get("_atera_query_status")) or default_status
    title = _as_str(_pick(alert, "Title", "title", "Message", "message", "Description", "description"))
    raw_category = _as_str(_pick(alert, "AlertCategory", "alertCategory", "AlertCategoryID", "Type", "type", "Category"))
    alert_type = _classify_alert_type(title=title, category=raw_category)
    return Alert(
        id=_as_str(_pick(alert, "AlertID", "alertId", "id", "Id")) or f"atera-alert-{index}",
        company_id=company_id,
        company_name=company_name,
        device_id=device_id,
        device_name=device_name or "Equipo desconocido",
        alert_type=alert_type,
        title=title or "Alerta sin título",
        severity=_normalize_severity(
            _as_str(_pick(alert, "Severity", "severity", "Priority", "priority")),
            title=title,
            category=raw_category,
        ),
        status=_normalize_status(raw_status) if raw_status else _status_from_archived(alert, query_status),
        created_at=_as_str(_pick(alert, "CreatedAt", "createdAt", "Created", "CreateDate", "created", "Date")) or datetime.now(UTC).isoformat(),
        resolved_at=_as_str(
            _pick(
                alert,
                "ArchivedDate",
                "archivedDate",
                "ResolvedAt",
                "resolvedAt",
                "ResolvedDate",
                "resolvedDate",
            )
        )
        or None,
        raw=alert,
    )


def _pick(payload: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in payload and payload[key] not in (None, ""):
            return payload[key]
    return None


def _as_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "si", "sÃ­", "required"}


def _detect_pending_reboot(agent: dict[str, Any]) -> bool | None:
    raw = _pick(
        agent,
        "PendingReboot",
        "pendingReboot",
        "RebootRequired",
        "rebootRequired",
        "RequiresReboot",
        "requiresReboot",
    )
    if raw is None:
        return None
    return _as_bool(raw)


def _classify_alert_type(title: str, category: str) -> str:
    text = f"{title} {category}".lower()
    if any(term in text for term in ("inicio de sesión", "inicio de sesion", "login", "logon", "failed", "authentication", "autenticación", "autenticacion")):
        return "Seguridad - intentos de acceso"
    if any(term in text for term in ("defender", "antivirus", "malware", "threat", "amenaza")):
        return "Seguridad - endpoint"
    if any(term in text for term in ("disco", "disk", "storage", "volumen", "volume")):
        return "Almacenamiento"
    if any(term in text for term in ("machine status unknown", "availability", "offline", "online status", "no ha establecido comunicación", "communication")):
        return "Disponibilidad"
    if any(term in text for term in ("cpu", "memoria", "memory", "performance", "rendimiento", "carga")):
        return "Rendimiento"
    if any(term in text for term in ("patch", "parche", "actualización", "actualizacion", "update")):
        return "Parches"
    if any(term in text for term in ("reboot", "reinicio")):
        return "Reinicio pendiente"
    if any(term in text for term in ("snmp", "tcp", "http", "network", "red")):
        return "Red y monitorización"
    return category or "Sin clasificar"


def _normalize_severity(value: str, title: str = "", category: str = "") -> Severity:
    title_normalized = title.strip().lower()
    category_normalized = category.strip().lower()
    if title_normalized == "machine status unknown" or category_normalized == "availability":
        return "low"

    normalized = value.strip().lower()
    if normalized in {"critical", "critico", "crÃ­tico", "fatal"}:
        return "critical"
    if normalized in {"high", "alta", "major"}:
        return "high"
    if normalized in {"medium", "media", "warning"}:
        return "medium"
    if normalized in {"low", "baja", "info", "informational"}:
        return "low"
    return "unknown"


def _normalize_status(value: str) -> AlertStatus:
    normalized = value.strip().lower()
    if normalized in {"open", "opened", "active", "new", "abierta"}:
        return "open"
    if normalized in {"closed", "resolved", "done", "cerrada", "resuelta"}:
        return "resolved"
    return "unknown"


def _status_from_archived(alert: dict[str, Any], default_status: str) -> AlertStatus:
    archived = _pick(alert, "Archived", "archived", "IsArchived", "isArchived")
    if archived is not None:
        return "resolved" if _as_bool(archived) else "open"
    if default_status in {"open", "resolved", "unknown"}:
        return default_status
    return "unknown"


def _detect_device_type(name: str, os_name: str | None, raw_type: str) -> str:
    combined = f"{name} {os_name or ''} {raw_type}".lower()
    if "server" in combined or "srv" in combined:
        return "server"
    if "laptop" in combined or "notebook" in combined or "lap" in combined:
        return "laptop"
    if "windows" in combined or "pc" in combined or "desktop" in combined:
        return "pc"
    return "unknown"


def _detect_device_status(agent: dict[str, Any]) -> str:
    raw = _as_str(_pick(agent, "Online", "online", "Status", "status", "Availability"))
    if isinstance(_pick(agent, "Online", "online"), bool):
        return "online" if _pick(agent, "Online", "online") else "offline"
    normalized = raw.lower()
    if normalized in {"true", "online", "available", "1"}:
        return "online"
    if normalized in {"false", "offline", "unavailable", "0"}:
        return "offline"
    return raw or "unknown"


def _count_severity(alerts: list[Alert], severity: str) -> int:
    return sum(1 for alert in alerts if alert.severity == severity)


def _minutes_ago(value: str, now: datetime) -> int:
    try:
        created = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return max(0, int((now - created).total_seconds() / 60))


def _age_text(minutes: int) -> str:
    if minutes <= 100:
        return f"Hace {minutes} min"

    days, remainder = divmod(minutes, 24 * 60)
    hours, mins = divmod(remainder, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days} d")
    if hours:
        parts.append(f"{hours} h")
    if mins or not parts:
        parts.append(f"{mins} min")
    return "Hace " + " ".join(parts)

