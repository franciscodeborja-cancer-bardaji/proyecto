import json
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import (
    AlertModel,
    CompanyModel,
    DeviceDailySnapshotModel,
    DeviceModel,
    DevicePatchModel,
    SyncRunModel,
)
from app.schemas import Alert, DashboardData, DevicePatch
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
    return f"alert_{hashlib.sha256(raw.encode('utf-8')).hexdigest()}"


def make_patch_id(patch: DevicePatch) -> str:
    normalized_name = " ".join(patch.name.lower().split())
    raw = "\x1f".join((patch.device_id, (patch.kb_id or "").lower(), normalized_name))
    return f"patch_{hashlib.sha256(raw.encode('utf-8')).hexdigest()}"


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

    seen_alert_ids: set[str] = set()
    for alert in data.alerts:
        alert_id = make_alert_id(alert)
        seen_alert_ids.add(alert_id)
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
        resolved_at = parse_datetime_safe(alert.resolved_at)
        if alert.status == "resolved":
            stored.resolved_at_atera = resolved_at or stored.resolved_at_atera or synced_at
        elif alert.status == "open":
            stored.resolved_at_atera = None
        stored.last_seen_at = synced_at
        stored.raw_json = json.dumps(alert.raw, ensure_ascii=False, default=str)

    if data.source == "atera":
        _persist_device_daily_snapshots(db, data, synced_at)
        _persist_device_patches(db, data, synced_at)
        _resolve_missing_alerts(
            db,
            company_ids={company.id for company in data.companies},
            seen_alert_ids=seen_alert_ids,
            resolved_at=synced_at,
        )


def _resolve_missing_alerts(
    db: Session,
    company_ids: set[str],
    seen_alert_ids: set[str],
    resolved_at: datetime,
) -> None:
    """Resolve alerts that disappeared from a successful real Atera snapshot.

    Atera's dashboard query returns open alerts only. An alert that was open in
    the previous snapshot and is absent from the current successful snapshot is
    therefore retained as history and marked resolved at the reconciliation
    time. Reconciliation is restricted to companies included in the snapshot.
    """
    if not company_ids:
        return

    statement = select(AlertModel).where(
        AlertModel.company_id.in_(company_ids),
        AlertModel.status == "open",
    )
    if seen_alert_ids:
        statement = statement.where(AlertModel.id.not_in(seen_alert_ids))

    for stored in db.scalars(statement):
        stored.status = "resolved"
        stored.resolved_at_atera = resolved_at


def _persist_device_daily_snapshots(
    db: Session,
    data: DashboardData,
    captured_at: datetime,
) -> None:
    snapshot_date = captured_at.date()
    device_ids = {device.id for device in data.devices}
    existing = (
        {
            row.device_id: row
            for row in db.scalars(
                select(DeviceDailySnapshotModel).where(
                    DeviceDailySnapshotModel.snapshot_date == snapshot_date,
                    DeviceDailySnapshotModel.device_id.in_(device_ids),
                )
            )
        }
        if device_ids
        else {}
    )

    for device in data.devices:
        stored = existing.get(device.id)
        if stored is None:
            stored = DeviceDailySnapshotModel(
                company_id=device.company_id,
                device_id=device.id,
                device_name=device.name,
                snapshot_date=snapshot_date,
                captured_at=captured_at,
            )
            db.add(stored)
        stored.company_id = device.company_id
        stored.device_name = device.name
        stored.captured_at = captured_at
        stored.status = device.status
        stored.last_seen = parse_datetime_safe(device.last_seen)
        stored.last_reboot_at = parse_datetime_safe(device.last_reboot)
        stored.pending_reboot = device.pending_reboot
        stored.pending_patches = device.pending_patches
        stored.os = device.os
        stored.os_version = device.os_version
        stored.os_build = device.os_build
        stored.processor = device.processor
        stored.memory_mb = device.memory_mb


def _persist_device_patches(
    db: Session,
    data: DashboardData,
    synced_at: datetime,
) -> None:
    seen_patch_ids: set[str] = set()
    stored_by_id: dict[str, DevicePatchModel] = {}
    for patch in data.patches:
        patch_id = make_patch_id(patch)
        seen_patch_ids.add(patch_id)
        stored = stored_by_id.get(patch_id) or db.get(DevicePatchModel, patch_id)
        if stored is None:
            stored = DevicePatchModel(
                id=patch_id,
                company_id=patch.company_id,
                device_id=patch.device_id,
                device_name=patch.device_name,
                name=patch.name,
                first_seen_at=synced_at,
                last_seen_at=synced_at,
            )
            db.add(stored)
        stored_by_id[patch_id] = stored
        stored.company_id = patch.company_id
        stored.device_id = patch.device_id
        stored.device_name = patch.device_name
        stored.name = patch.name
        stored.kb_id = patch.kb_id
        stored.patch_class = patch.patch_class
        stored.provider_status = patch.provider_status
        stored.is_active = True
        stored.last_seen_at = synced_at
        stored.no_longer_reported_at = None
        stored.raw_json = json.dumps(patch.raw, ensure_ascii=False, default=str)

    synced_device_ids = set(data.patches_synced_device_ids)
    if not synced_device_ids:
        return

    statement = select(DevicePatchModel).where(
        DevicePatchModel.device_id.in_(synced_device_ids),
        DevicePatchModel.is_active.is_(True),
    )
    if seen_patch_ids:
        statement = statement.where(DevicePatchModel.id.not_in(seen_patch_ids))

    for stored in db.scalars(statement):
        stored.is_active = False
        stored.no_longer_reported_at = synced_at
