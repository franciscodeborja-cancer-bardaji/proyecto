import json
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import AlertModel, CompanyModel, DeviceModel, SyncRunModel
from app.schemas import Alert, DashboardData
from app.services.data_provider import get_dashboard_data as get_provider_data
from app.services.datetime_utils import parse_datetime_safe


@dataclass
class SyncResult:
    customers_count: int
    devices_count: int
    alerts_count: int
    source: str
    success: bool
    error_message: str | None = None


def make_alert_id(alert: Alert) -> str:
    """Return a stable database key even when Atera omits the alert identifier."""
    external_id = alert.id.strip()
    is_generated_provider_id = external_id.startswith("atera-alert-")
    if external_id and not is_generated_provider_id:
        prefix = "mock" if alert.raw.get("mock") else "atera"
        return f"{prefix}_{external_id}"

    raw = "\x1f".join(
        (
            alert.company_id,
            alert.device_name,
            alert.title,
            alert.severity,
            alert.created_at,
        )
    )
    import hashlib

    return f"alert_{hashlib.sha256(raw.encode('utf-8')).hexdigest()}"


async def sync_current_data(
    db: Session, settings: Settings | None = None
) -> SyncResult:
    settings = settings or get_settings()
    started_at = datetime.now(UTC)
    run = SyncRunModel(source="unknown", started_at=started_at, success=False)
    db.add(run)

    try:
        data = await get_provider_data(settings)
        if data.source == "atera_fallback":
            run.source = data.source
            run.finished_at = datetime.now(UTC)
            run.error_message = data.warning or "Atera no devolvió datos utilizables."
            db.commit()
            return SyncResult(0, 0, 0, run.source, False, run.error_message)

        _persist_dashboard_data(db, data, started_at)
        run.source = data.source
        run.success = True
        run.customers_count = len(data.companies)
        run.devices_count = len(data.devices)
        run.alerts_count = len(data.alerts)
        run.error_message = data.warning
        run.finished_at = datetime.now(UTC)
        db.commit()
        return SyncResult(
            customers_count=run.customers_count,
            devices_count=run.devices_count,
            alerts_count=run.alerts_count,
            source=data.source,
            success=True,
            error_message=data.warning,
        )
    except Exception as exc:
        db.rollback()
        failed_run = SyncRunModel(
            source="error",
            started_at=started_at,
            finished_at=datetime.now(UTC),
            success=False,
            error_message=str(exc),
        )
        db.add(failed_run)
        db.commit()
        return SyncResult(0, 0, 0, "error", False, str(exc))


def _persist_dashboard_data(db: Session, data: DashboardData, synced_at: datetime) -> None:
    for company in data.companies:
        stored = db.get(CompanyModel, company.id)
        if stored is None:
            stored = CompanyModel(id=company.id, name=company.name)
            db.add(stored)
        stored.name = company.name
        stored.status = company.status
        stored.priority_score = company.priority_score
        stored.last_sync_at = synced_at

    db.flush()

    for device in data.devices:
        stored = db.get(DeviceModel, device.id)
        if stored is None:
            stored = DeviceModel(id=device.id, company_id=device.company_id, name=device.name)
            db.add(stored)
        stored.company_id = device.company_id
        stored.name = device.name
        stored.device_type = device.device_type
        stored.os = device.os
        stored.ip = device.ip
        stored.last_seen = parse_datetime_safe(device.last_seen)
        stored.status = device.status
        stored.is_server = device.device_type == "server"
        stored.pending_patches = device.pending_patches
        stored.pending_reboot = device.pending_reboot

    db.flush()

    for alert in data.alerts:
        alert_id = make_alert_id(alert)
        stored = db.get(AlertModel, alert_id)
        if stored is None:
            stored = AlertModel(
                id=alert_id,
                company_id=alert.company_id,
                company_name=alert.company_name,
                device_name=alert.device_name,
                alert_type=alert.alert_type,
                title=alert.title,
                severity=alert.severity,
                status=alert.status,
                first_seen_at=synced_at,
                last_seen_at=synced_at,
            )
            db.add(stored)
        stored.external_id = alert.id if not alert.id.startswith("atera-alert-") else None
        stored.company_id = alert.company_id
        stored.company_name = alert.company_name
        stored.device_id = alert.device_id
        stored.device_name = alert.device_name
        stored.alert_type = alert.alert_type
        stored.title = alert.title
        stored.severity = alert.severity
        stored.status = alert.status
        stored.created_at_atera = parse_datetime_safe(alert.created_at)
        stored.resolved_at_atera = synced_at if alert.status == "resolved" else None
        stored.last_seen_at = synced_at
        stored.raw_json = json.dumps(alert.raw, ensure_ascii=False, default=str)
