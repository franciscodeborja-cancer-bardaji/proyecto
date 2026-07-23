import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import (
    AlertModel,
    DeviceDailySnapshotModel,
    DeviceModel,
    DevicePatchModel,
    MonthlyReportContentModel,
    MonthlyReportModel,
)

MONTH_NAMES_ES = (
    "",
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
HIDDEN_ALERT_TITLE = "machine status unknown"


class ReportClosedError(ValueError):
    pass


@dataclass
class ReportSelection:
    alert_ids: set[str] = field(default_factory=set)
    patch_ids: set[str] = field(default_factory=set)
    applied_patch_ids: set[str] = field(default_factory=set)
    offline_device_ids: set[str] = field(default_factory=set)
    legacy_device_ids: set[str] = field(default_factory=set)
    reboot_device_ids: set[str] = field(default_factory=set)

    def to_dict(self) -> dict[str, list[str]]:
        return {
            "alert_ids": sorted(self.alert_ids),
            "patch_ids": sorted(self.patch_ids),
            "applied_patch_ids": sorted(self.applied_patch_ids),
            "offline_device_ids": sorted(self.offline_device_ids),
            "legacy_device_ids": sorted(self.legacy_device_ids),
            "reboot_device_ids": sorted(self.reboot_device_ids),
        }

    @classmethod
    def from_dict(cls, value: dict | None) -> "ReportSelection":
        source = value or {}
        return cls(
            alert_ids=set(source.get("alert_ids", [])),
            patch_ids=set(source.get("patch_ids", [])),
            applied_patch_ids=set(source.get("applied_patch_ids", [])),
            offline_device_ids=set(source.get("offline_device_ids", [])),
            legacy_device_ids=set(source.get("legacy_device_ids", [])),
            reboot_device_ids=set(source.get("reboot_device_ids", [])),
        )


@dataclass
class MonthlyReportData:
    year: int
    month: int
    period_label: str
    alerts: list = field(default_factory=list)
    patches: list = field(default_factory=list)
    available_patches: list = field(default_factory=list)
    applied_patch_candidates: list = field(default_factory=list)
    offline_devices: list = field(default_factory=list)
    legacy_devices: list = field(default_factory=list)
    reboot_devices: list = field(default_factory=list)
    alerts_by_severity: dict[str, int] = field(default_factory=dict)
    patches_by_status: dict[str, int] = field(default_factory=dict)
    total_devices: int = 0
    affected_devices: int = 0
    pending_reboots: int | None = None
    snapshot_days: int = 0
    expected_snapshot_days: int = 0


def validate_period(year: int, month: int) -> None:
    if year < 2020 or year > 2100 or month < 1 or month > 12:
        raise ValueError("Periodo no válido")


def get_monthly_report(db: Session, company_id: str, year: int, month: int) -> MonthlyReportModel | None:
    validate_period(year, month)
    return db.scalar(
        select(MonthlyReportModel).where(
            MonthlyReportModel.company_id == company_id,
            MonthlyReportModel.report_year == year,
            MonthlyReportModel.report_month == month,
        )
    )


def get_report_content(db: Session, report: MonthlyReportModel | None) -> MonthlyReportContentModel | None:
    return db.get(MonthlyReportContentModel, report.id) if report and report.id else None


def get_report_selection(
    db: Session, report: MonthlyReportModel | None, data: MonthlyReportData
) -> ReportSelection:
    content = get_report_content(db, report)
    if content and content.selection_json:
        try:
            return ReportSelection.from_dict(json.loads(content.selection_json))
        except (TypeError, ValueError):
            pass
    return default_report_selection(data)


def default_report_selection(data: MonthlyReportData) -> ReportSelection:
    available_patches = data.available_patches or [
        item for item in data.patches if getattr(item, "is_active", True)
    ]
    return ReportSelection(
        alert_ids={item.id for item in data.alerts},
        # Los parches que dejaron de aparecer requieren confirmacion manual
        # antes de presentarlos como aplicados por el tecnico.
        patch_ids={item.id for item in available_patches},
        offline_device_ids={item.device_id for item in data.offline_devices},
        legacy_device_ids={item.device_id for item in data.legacy_devices},
        reboot_device_ids={item.device_id for item in data.reboot_devices},
    )


def save_monthly_report(
    db: Session,
    company_id: str,
    year: int,
    month: int,
    *,
    prepared_by: str,
    visits: str,
    observations: str,
    conclusions: str,
    selection: ReportSelection | None = None,
) -> MonthlyReportModel:
    report = get_monthly_report(db, company_id, year, month)
    if report is not None and report.status == "closed":
        raise ReportClosedError("El informe está cerrado y no se puede modificar")
    if report is None:
        report = MonthlyReportModel(company_id=company_id, report_year=year, report_month=month)
        db.add(report)
        db.flush()
    report.prepared_by = prepared_by.strip()
    report.visits = visits.strip()
    report.observations = observations.strip()
    report.conclusions = conclusions.strip()
    report.status = "draft"
    if selection is not None:
        content = get_report_content(db, report)
        if content is None:
            content = MonthlyReportContentModel(report_id=report.id)
            db.add(content)
        content.selection_json = json.dumps(selection.to_dict(), ensure_ascii=False)
    db.commit()
    db.refresh(report)
    return report


def close_monthly_report(
    db: Session,
    report: MonthlyReportModel,
    company_name: str,
    data: MonthlyReportData,
    selection: ReportSelection,
) -> dict:
    if report.status == "closed":
        raise ReportClosedError("El informe ya está cerrado")
    frozen = _freeze_data(report, company_name, data, selection)
    content = get_report_content(db, report)
    if content is None:
        content = MonthlyReportContentModel(report_id=report.id)
        db.add(content)
    content.selection_json = json.dumps(selection.to_dict(), ensure_ascii=False)
    content.frozen_data_json = json.dumps(frozen, ensure_ascii=False)
    content.closed_at = datetime.now(UTC)
    report.status = "closed"
    db.commit()
    return frozen


def reopen_monthly_report(db: Session, report: MonthlyReportModel) -> MonthlyReportModel:
    if report.status != "closed":
        raise ValueError("El informe ya esta abierto")
    content = get_report_content(db, report)
    if content is not None:
        content.frozen_data_json = None
        content.closed_at = None
    report.status = "draft"
    db.commit()
    db.refresh(report)
    return report


def get_frozen_report_data(db: Session, report: MonthlyReportModel) -> dict | None:
    content = get_report_content(db, report)
    if not content or not content.frozen_data_json:
        return None
    try:
        frozen = json.loads(content.frozen_data_json)
    except (TypeError, ValueError):
        return None
    patches = frozen.get("patches", [])
    frozen.setdefault(
        "available_patches",
        [item for item in patches if item.get("report_status") != "applied"],
    )
    frozen.setdefault(
        "applied_patches",
        [item for item in patches if item.get("report_status") == "applied"],
    )
    return frozen


def build_monthly_report_data(db: Session, company_id: str, year: int, month: int) -> MonthlyReportData:
    validate_period(year, month)
    start_utc, end_utc = _period_bounds(year, month)
    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    alert_date = or_(
        and_(AlertModel.created_at_atera >= start_utc, AlertModel.created_at_atera < end_utc),
        and_(AlertModel.first_seen_at >= start_utc, AlertModel.first_seen_at < end_utc),
    )
    alerts = list(
        db.scalars(
            select(AlertModel)
            .where(AlertModel.company_id == company_id, alert_date)
            .order_by(AlertModel.created_at_atera.desc(), AlertModel.first_seen_at.desc())
        ).all()
    )
    alerts = [item for item in alerts if item.title.strip().casefold() != HIDDEN_ALERT_TITLE]

    patches = list(
        db.scalars(
            select(DevicePatchModel)
            .where(
                DevicePatchModel.company_id == company_id,
                DevicePatchModel.first_seen_at < end_utc,
                or_(
                    DevicePatchModel.no_longer_reported_at.is_(None),
                    DevicePatchModel.no_longer_reported_at >= start_utc,
                ),
            )
            .order_by(DevicePatchModel.device_name, DevicePatchModel.name)
        ).all()
    )

    snapshots = list(
        db.scalars(
            select(DeviceDailySnapshotModel)
            .where(
                DeviceDailySnapshotModel.company_id == company_id,
                DeviceDailySnapshotModel.snapshot_date >= start_date,
                DeviceDailySnapshotModel.snapshot_date < end_date,
            )
            .order_by(DeviceDailySnapshotModel.snapshot_date.desc(), DeviceDailySnapshotModel.captured_at.desc())
        ).all()
    )
    latest_by_device: dict[str, DeviceDailySnapshotModel] = {}
    for snapshot in snapshots:
        latest_by_device.setdefault(snapshot.device_id, snapshot)

    offline_devices = [
        item for item in latest_by_device.values() if item.status.strip().casefold() not in {"online", "up", "active"}
    ]
    legacy_devices = [
        item for item in latest_by_device.values() if _is_legacy_windows(item.os, item.os_version)
    ]
    reboot_devices = [item for item in latest_by_device.values() if item.pending_reboot is True]
    devices = list(db.scalars(select(DeviceModel).where(DeviceModel.company_id == company_id)).all())
    reboot_values = [item.pending_reboot for item in latest_by_device.values()]
    known_reboots = [value for value in reboot_values if value is not None]
    today = date.today()
    if today < start_date:
        expected_snapshot_days = 0
    elif today >= end_date:
        expected_snapshot_days = (end_date - start_date).days
    else:
        expected_snapshot_days = (today - start_date).days + 1

    severity_counts = {key: 0 for key in ("critical", "high", "medium", "low", "unknown")}
    for alert in alerts:
        severity_counts[alert.severity if alert.severity in severity_counts else "unknown"] += 1
    patch_counts: dict[str, int] = {}
    for patch in patches:
        label = patch.provider_status or "unknown"
        patch_counts[label] = patch_counts.get(label, 0) + 1
    available_patches = [item for item in patches if item.is_active]
    applied_patch_candidates = [
        item
        for item in patches
        if not item.is_active
        and item.no_longer_reported_at is not None
        and start_utc <= item.no_longer_reported_at < end_utc
    ]

    sort_name = lambda item: item.device_name.casefold()
    return MonthlyReportData(
        year=year,
        month=month,
        period_label=f"{MONTH_NAMES_ES[month].capitalize()} de {year}",
        alerts=alerts,
        patches=patches,
        available_patches=available_patches,
        applied_patch_candidates=applied_patch_candidates,
        offline_devices=sorted(offline_devices, key=sort_name),
        legacy_devices=sorted(legacy_devices, key=sort_name),
        reboot_devices=sorted(reboot_devices, key=sort_name),
        alerts_by_severity=severity_counts,
        patches_by_status=patch_counts,
        total_devices=len(latest_by_device) if latest_by_device else len(devices),
        affected_devices=len({item.device_id or item.device_name for item in alerts}),
        pending_reboots=sum(1 for value in known_reboots if value) if known_reboots else None,
        snapshot_days=len({item.snapshot_date for item in snapshots}),
        expected_snapshot_days=expected_snapshot_days,
    )


def _freeze_data(
    report: MonthlyReportModel,
    company_name: str,
    data: MonthlyReportData,
    selection: ReportSelection,
) -> dict:
    alerts = [_alert_to_dict(item) for item in data.alerts if item.id in selection.alert_ids]
    patches = []
    for item in data.patches:
        if item.is_active and item.id in selection.patch_ids:
            patches.append(_patch_to_dict(item, report_status="available"))
        elif not item.is_active and item.id in selection.applied_patch_ids:
            patches.append(_patch_to_dict(item, report_status="applied"))
    available_patches = [item for item in patches if item["report_status"] == "available"]
    applied_patches = [item for item in patches if item["report_status"] == "applied"]
    offline = [
        _device_to_dict(item) for item in data.offline_devices if item.device_id in selection.offline_device_ids
    ]
    legacy = [
        _device_to_dict(item) for item in data.legacy_devices if item.device_id in selection.legacy_device_ids
    ]
    reboots = [
        _device_to_dict(item) for item in data.reboot_devices if item.device_id in selection.reboot_device_ids
    ]
    severity_counts = {key: 0 for key in ("critical", "high", "medium", "low", "unknown")}
    for alert in alerts:
        severity = alert["severity"] if alert["severity"] in severity_counts else "unknown"
        severity_counts[severity] += 1
    patch_counts: dict[str, int] = {}
    for patch in patches:
        status = patch["provider_status"] or "unknown"
        patch_counts[status] = patch_counts.get(status, 0) + 1
    return {
        "company_id": report.company_id,
        "company_name": company_name,
        "year": report.report_year,
        "month": report.report_month,
        "period_label": data.period_label,
        "closed_at": datetime.now(UTC).isoformat(),
        "prepared_by": report.prepared_by,
        "visits": report.visits,
        "observations": report.observations,
        "conclusions": report.conclusions,
        "alerts": alerts,
        "patches": patches,
        "available_patches": available_patches,
        "applied_patches": applied_patches,
        "offline_devices": offline,
        "legacy_devices": legacy,
        "reboot_devices": reboots,
        "alerts_by_severity": severity_counts,
        "patches_by_status": patch_counts,
        "total_devices": data.total_devices,
        "affected_devices": len({item["device_id"] or item["device_name"] for item in alerts}),
        "pending_reboots": len(reboots),
        "snapshot_days": data.snapshot_days,
        "expected_snapshot_days": data.expected_snapshot_days,
    }


def _alert_to_dict(item: AlertModel) -> dict:
    return {
        "id": item.id,
        "device_id": item.device_id,
        "device_name": item.device_name,
        "alert_type": item.alert_type,
        "title": item.title,
        "severity": item.severity,
        "status": item.status,
        "created_at": _iso(item.created_at_atera or item.first_seen_at),
        "last_seen_at": _iso(item.last_seen_at),
    }


def _patch_to_dict(item: DevicePatchModel, *, report_status: str) -> dict:
    return {
        "id": item.id,
        "device_id": item.device_id,
        "device_name": item.device_name,
        "name": item.name,
        "kb_id": item.kb_id,
        "patch_class": item.patch_class,
        "provider_status": item.provider_status,
        "report_status": report_status,
        "is_active": item.is_active,
        "first_seen_at": _iso(item.first_seen_at),
        "last_seen_at": _iso(item.last_seen_at),
        "no_longer_reported_at": _iso(item.no_longer_reported_at),
    }


def _device_to_dict(item: DeviceDailySnapshotModel) -> dict:
    return {
        "device_id": item.device_id,
        "device_name": item.device_name,
        "status": item.status,
        "last_seen": _iso(item.last_seen),
        "pending_reboot": item.pending_reboot,
        "pending_patches": item.pending_patches,
        "os": item.os,
        "os_version": item.os_version,
        "os_build": item.os_build,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _period_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    try:
        madrid = ZoneInfo("Europe/Madrid")
        start_zone = end_zone = madrid
    except ZoneInfoNotFoundError:
        start_zone = timezone(timedelta(hours=_madrid_month_start_offset(month)))
        next_month = 1 if month == 12 else month + 1
        end_zone = timezone(timedelta(hours=_madrid_month_start_offset(next_month)))
    start_local = datetime(year, month, 1, tzinfo=start_zone)
    end_local = (
        datetime(year + 1, 1, 1, tzinfo=end_zone)
        if month == 12
        else datetime(year, month + 1, 1, tzinfo=end_zone)
    )
    return start_local.astimezone(UTC).replace(tzinfo=None), end_local.astimezone(UTC).replace(tzinfo=None)


def _madrid_month_start_offset(month: int) -> int:
    return 2 if 4 <= month <= 10 else 1


def _is_legacy_windows(os_name: str | None, os_version: str | None) -> bool:
    value = f"{os_name or ''} {os_version or ''}".casefold()
    legacy_markers = (
        "windows 10",
        "windows 8",
        "windows 7",
        "windows vista",
        "windows xp",
        "server 2012",
        "server 2008",
        "server 2003",
    )
    return any(marker in value for marker in legacy_markers)
