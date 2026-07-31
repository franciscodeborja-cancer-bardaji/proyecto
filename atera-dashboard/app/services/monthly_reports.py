import calendar
import hashlib
import json
import re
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
    PendingRebootEventModel,
)
from app.services.report_business_rules import (
    classify_incident_problem,
    infer_patch_report_status,
    patch_sort_key,
    should_include_patch,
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
PATCH_STATUS_POLICY_VERSION = 2


class ReportClosedError(ValueError):
    pass


@dataclass
class ReportSelection:
    alert_ids: set[str] = field(default_factory=set)
    alert_classifications: dict[str, str] = field(default_factory=dict)
    patch_ids: set[str] = field(default_factory=set)
    patch_statuses: dict[str, str] = field(default_factory=dict)
    applied_patch_ids: set[str] = field(default_factory=set)
    applied_patch_dates: dict[str, str] = field(default_factory=dict)
    offline_device_ids: set[str] = field(default_factory=set)
    legacy_device_ids: set[str] = field(default_factory=set)
    reboot_device_ids: set[str] = field(default_factory=set)
    manual_reboots: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "alert_ids": sorted(self.alert_ids),
            "alert_classifications": self.alert_classifications,
            "patch_ids": sorted(self.patch_ids),
            "patch_statuses": self.patch_statuses,
            "patch_status_policy_version": PATCH_STATUS_POLICY_VERSION,
            "applied_patch_ids": sorted(self.applied_patch_ids),
            "applied_patch_dates": self.applied_patch_dates,
            "offline_device_ids": sorted(self.offline_device_ids),
            "legacy_device_ids": sorted(self.legacy_device_ids),
            "reboot_device_ids": sorted(self.reboot_device_ids),
            "manual_reboots": self.manual_reboots,
        }

    @property
    def manual_reboots_text(self) -> str:
        return "\n".join(
            " | ".join(
                (
                    item.get("device_name", ""),
                    item.get("reboot_date", ""),
                    item.get("status", ""),
                    item.get("observations", ""),
                )
            ).rstrip(" |")
            for item in self.manual_reboots
            if item.get("source", "manual") in {"manual", "atera"}
        )

    @classmethod
    def from_dict(cls, value: dict | None) -> "ReportSelection":
        source = value or {}
        applied_patch_ids = set(source.get("applied_patch_ids", []))
        if "applied_patch_dates" not in source:
            applied_patch_ids = set()
        patch_statuses = {
            str(key): str(item_value)
            for key, item_value in source.get("patch_statuses", {}).items()
            if item_value in {"available", "update", "urgent", "error", "applied"}
        }
        if int(source.get("patch_status_policy_version") or 0) < PATCH_STATUS_POLICY_VERSION:
            # La version anterior proponia urgencia automaticamente. Se
            # neutralizan solo esos valores heredados; error y actualizado se
            # mantienen porque pudieron ser confirmaciones reales.
            patch_statuses = {
                key: "available" if item_value in {"urgent", "update"} else item_value
                for key, item_value in patch_statuses.items()
            }
        return cls(
            alert_ids=set(source.get("alert_ids", [])),
            alert_classifications={
                str(key): str(value)
                for key, value in source.get("alert_classifications", {}).items()
                if value in {"problem", "false_positive"}
            },
            patch_ids=set(source.get("patch_ids", [])),
            patch_statuses=patch_statuses,
            applied_patch_ids=applied_patch_ids,
            applied_patch_dates={
                str(key): str(value)
                for key, value in source.get("applied_patch_dates", {}).items()
                if value
            },
            offline_device_ids=set(source.get("offline_device_ids", [])),
            legacy_device_ids=set(source.get("legacy_device_ids", [])),
            reboot_device_ids=set(source.get("reboot_device_ids", [])),
            manual_reboots=[
                {
                    "device_name": str(item.get("device_name", "")).strip(),
                    "reboot_date": str(item.get("reboot_date", "")).strip(),
                    "status": str(item.get("status", "")).strip(),
                    "observations": str(item.get("observations", "")).strip(),
                    "source": str(item.get("source", "manual")).strip() or "manual",
                }
                for item in source.get("manual_reboots", [])
                if isinstance(item, dict) and str(item.get("device_name", "")).strip()
            ],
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
    external_reboots: list[dict[str, str]] = field(default_factory=list)
    alerts_by_severity: dict[str, int] = field(default_factory=dict)
    patches_by_status: dict[str, int] = field(default_factory=dict)
    total_devices: int = 0
    affected_devices: int = 0
    pending_reboots: int | None = None
    snapshot_days: int = 0
    expected_snapshot_days: int = 0
    period_end_date: str = ""


@dataclass
class ReportIncident:
    id: str
    member_ids: list[str]
    device_id: str | None
    device_name: str
    alert_type: str
    title: str
    problem: str
    severity: str
    status: str
    created_at: datetime
    resolved_at: datetime | None
    occurrences: int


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
            selection = ReportSelection.from_dict(json.loads(content.selection_json))
            current_alert_ids = {item.id for item in data.alerts}
            # Las primeras versiones guardaban IDs de eventos Atera. Desde que
            # el informe agrupa por equipo, problema y dia se usan IDs de
            # incidencia. Si no coincide ninguno, migramos la seleccion al
            # conjunto actual para no dejar el informe vacio tras el backfill.
            if selection.alert_ids and not selection.alert_ids.intersection(current_alert_ids):
                selection.alert_ids = current_alert_ids
                selection.alert_classifications = {}
            for alert in data.alerts:
                selection.alert_classifications.setdefault(
                    alert.id,
                    classify_incident_problem(getattr(alert, "problem", alert.title)),
                )
            for patch in data.available_patches:
                selection.patch_statuses.setdefault(
                    patch.id, infer_patch_report_status(patch)
                )
            return selection
        except (TypeError, ValueError):
            pass
    return default_report_selection(data)


def default_report_selection(data: MonthlyReportData) -> ReportSelection:
    available_patches = data.available_patches or [
        item for item in data.patches if getattr(item, "is_active", True)
    ]
    return ReportSelection(
        alert_ids={item.id for item in data.alerts},
        alert_classifications={
            item.id: classify_incident_problem(getattr(item, "problem", item.title))
            for item in data.alerts
        },
        # Los parches que dejaron de aparecer requieren confirmacion manual
        # antes de presentarlos como aplicados por el tecnico.
        patch_ids={item.id for item in available_patches},
        patch_statuses={
            item.id: infer_patch_report_status(item) for item in available_patches
        },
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
    _validate_applied_patch_dates(report, selection)
    _validate_manual_reboot_dates(report, selection)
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
    alerts = frozen.get("alerts", [])
    if isinstance(alerts, list):
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            alert.setdefault("member_ids", [alert["id"]] if alert.get("id") else [])
            alert.setdefault("problem", alert.get("title") or "Sin descripción")
            alert.setdefault("report_status", "problem")
            try:
                alert["occurrences"] = max(1, int(alert.get("occurrences") or 1))
            except (TypeError, ValueError):
                alert["occurrences"] = 1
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


def build_monthly_report_data(
    db: Session,
    company_id: str,
    year: int,
    month: int,
) -> MonthlyReportData:
    validate_period(year, month)
    start_utc, end_utc = _period_bounds(year, month)
    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    alert_date = or_(
        and_(AlertModel.created_at_atera >= start_utc, AlertModel.created_at_atera < end_utc),
        and_(
            AlertModel.created_at_atera.is_(None),
            AlertModel.first_seen_at >= start_utc,
            AlertModel.first_seen_at < end_utc,
        ),
    )
    raw_alerts = list(
        db.scalars(
            select(AlertModel)
            .where(AlertModel.company_id == company_id, alert_date)
            .order_by(AlertModel.created_at_atera.desc(), AlertModel.first_seen_at.desc())
        ).all()
    )
    raw_alerts = [
        item for item in raw_alerts if item.title.strip().casefold() != HIDDEN_ALERT_TITLE
    ]
    alerts = _group_report_incidents(raw_alerts, year, month)

    all_patches = list(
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
    # El informe conserva actualizaciones de software y seguridad, pero evita
    # llenar la tabla con drivers menores salvo que sean criticos.
    patches = sorted(
        (item for item in all_patches if should_include_patch(item)),
        key=patch_sort_key,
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

    # Solo una ausencia prolongada aporta valor al informe. Para el mes en
    # curso se compara con el momento actual; para meses cerrados, con el final
    # del periodo solicitado.
    reference_utc = min(datetime.now(UTC).replace(tzinfo=None), end_utc)
    offline_cutoff = reference_utc - timedelta(days=15)
    offline_devices = [
        item
        for item in latest_by_device.values()
        if item.status.strip().casefold() not in {"online", "up", "active"}
        and item.last_seen is not None
        and _as_utc(item.last_seen).replace(tzinfo=None) < offline_cutoff
    ]
    legacy_devices = [
        item for item in latest_by_device.values() if _is_legacy_windows(item.os, item.os_version)
    ]
    reboot_devices = [item for item in latest_by_device.values() if item.pending_reboot is True]
    devices = list(db.scalars(select(DeviceModel).where(DeviceModel.company_id == company_id)).all())
    reboot_events = list(
        db.scalars(
            select(PendingRebootEventModel)
            .where(
                PendingRebootEventModel.company_id == company_id,
                PendingRebootEventModel.detected_at >= start_utc,
                PendingRebootEventModel.detected_at < end_utc,
            )
            .order_by(PendingRebootEventModel.detected_at.desc())
        ).all()
    )
    latest_reboot_by_device: dict[str, PendingRebootEventModel] = {}
    for event in reboot_events:
        latest_reboot_by_device.setdefault(event.device_name.casefold(), event)
    external_reboots = [
        {
            "device_name": event.device_name,
            "reboot_date": event.detected_on.isoformat(),
            "status": "Pendiente de reinicio",
            "observations": event.observations or "Urgente reiniciar",
            "source": "powershell",
        }
        for event in latest_reboot_by_device.values()
        if event.pending
    ]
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
        external_reboots=external_reboots,
        alerts_by_severity=severity_counts,
        patches_by_status=patch_counts,
        total_devices=len(latest_by_device) if latest_by_device else len(devices),
        affected_devices=len({item.device_id or item.device_name for item in alerts}),
        pending_reboots=sum(1 for value in known_reboots if value) if known_reboots else None,
        snapshot_days=len({item.snapshot_date for item in snapshots}),
        expected_snapshot_days=expected_snapshot_days,
        period_end_date=(end_date - timedelta(days=1)).isoformat(),
    )


def _freeze_data(
    report: MonthlyReportModel,
    company_name: str,
    data: MonthlyReportData,
    selection: ReportSelection,
) -> dict:
    alerts = [
        _alert_to_dict(
            item,
            report_status=selection.alert_classifications.get(
                item.id,
                classify_incident_problem(getattr(item, "problem", item.title)),
            ),
        )
        for item in data.alerts
        if item.id in selection.alert_ids
    ]
    patches = []
    for item in data.patches:
        if item.is_active and item.id in selection.patch_ids:
            patches.append(
                _patch_to_dict(
                    item,
                    report_status=selection.patch_statuses.get(
                        item.id, infer_patch_report_status(item)
                    ),
                )
            )
        elif not item.is_active and item.id in selection.applied_patch_ids:
            patches.append(
                _patch_to_dict(
                    item,
                    report_status="applied",
                    applied_at=selection.applied_patch_dates.get(item.id),
                )
            )
    available_patches = [item for item in patches if item["report_status"] != "applied"]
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
    reboots.extend(
        {
            "device_id": None,
            **item,
        }
        for item in data.external_reboots
    )
    reboots.extend(
        {
            "device_id": None,
            "device_name": item["device_name"],
            "reboot_date": item.get("reboot_date"),
            "status": item.get("status") or "Pendiente de reinicio",
            "observations": item.get("observations") or "",
            "source": item.get("source") or "manual",
        }
        for item in selection.manual_reboots
    )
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
        "pending_reboots": (
            len(reboots)
            if reboots or data.pending_reboots is not None
            else None
        ),
        "snapshot_days": data.snapshot_days,
        "expected_snapshot_days": data.expected_snapshot_days,
    }


def _alert_to_dict(item, *, report_status: str = "problem") -> dict:
    created_at = getattr(item, "created_at", None)
    if isinstance(item, AlertModel):
        created_at = item.created_at_atera or item.first_seen_at
    return {
        "id": item.id,
        "member_ids": list(getattr(item, "member_ids", [item.id])),
        "device_id": item.device_id,
        "device_name": item.device_name,
        "alert_type": item.alert_type,
        "title": item.title,
        "problem": getattr(item, "problem", item.title),
        "severity": item.severity,
        "status": item.status,
        "report_status": report_status,
        "created_at": _iso(created_at),
        "resolved_at": _iso(getattr(item, "resolved_at", None) or getattr(item, "resolved_at_atera", None)),
        "occurrences": int(getattr(item, "occurrences", 1)),
    }


def _patch_to_dict(
    item: DevicePatchModel,
    *,
    report_status: str,
    applied_at: str | None = None,
) -> dict:
    return {
        "id": item.id,
        "device_id": item.device_id,
        "device_name": item.device_name,
        "name": item.name,
        "kb_id": item.kb_id,
        "patch_class": item.patch_class,
        "provider_status": item.provider_status,
        "report_status": report_status,
        "applied_at": applied_at,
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
        "last_reboot_at": _iso(item.last_reboot_at),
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


def _group_report_incidents(
    alerts: list[AlertModel], year: int, month: int
) -> list[ReportIncident]:
    timezone_local = _madrid_timezone(month)
    groups: dict[tuple[str, str, date], list[AlertModel]] = {}
    for alert in alerts:
        created = alert.created_at_atera or alert.first_seen_at
        local_day = _as_utc(created).astimezone(timezone_local).date()
        key = (alert.device_name.casefold(), alert.title.casefold(), local_day)
        groups.setdefault(key, []).append(alert)

    incidents: list[ReportIncident] = []
    for (_, _, local_day), members in groups.items():
        members.sort(key=lambda item: item.created_at_atera or item.first_seen_at)
        first = members[0]
        created_at = min(item.created_at_atera or item.first_seen_at for item in members)
        resolved_values = [item.resolved_at_atera for item in members if item.resolved_at_atera]
        has_open = any(item.status == "open" for item in members)
        resolved_at = None if has_open else (max(resolved_values) if resolved_values else None)
        severity = max(
            (item.severity for item in members),
            key=lambda value: {"unknown": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}.get(value, 0),
        )
        digest = hashlib.sha256(
            "\x1f".join(
                (first.company_id, first.device_name.casefold(), first.title.casefold(), local_day.isoformat())
            ).encode("utf-8")
        ).hexdigest()[:32]
        incidents.append(
            ReportIncident(
                id=f"incident_{digest}",
                member_ids=[item.id for item in members],
                device_id=first.device_id,
                device_name=first.device_name,
                alert_type=first.alert_type,
                title=first.title,
                problem=_incident_problem(members),
                severity=severity,
                status="open" if has_open else "resolved",
                created_at=created_at,
                resolved_at=resolved_at,
                occurrences=len(members),
            )
        )
    return sorted(incidents, key=lambda item: (item.created_at, item.device_name.casefold()))


def _incident_problem(alerts: list[AlertModel]) -> str:
    messages = []
    for alert in alerts:
        try:
            payload = json.loads(alert.raw_json or "{}")
        except (TypeError, ValueError):
            payload = {}
        messages.append(str(payload.get("AlertMessage") or payload.get("alertMessage") or ""))

    title = alerts[0].title
    title_normalized = title.casefold()
    if "memoria" in title_normalized:
        values = _percentages(messages, r"uso de memoria\s+([0-9]+(?:[.,][0-9]+)?)%")
        return _metric_problem("Memoria", values)
    if "disco" in title_normalized and "temperatura" not in title_normalized:
        values = _percentages(messages, r"uso del disco\s*\([^)]*\)\s+([0-9]+(?:[.,][0-9]+)?)%")
        drive = re.search(r"\(([^)]+)\)", title)
        label = f"Disco ({drive.group(1).strip()})" if drive else "Disco"
        return _metric_problem(label, values)
    if "cpu" in title_normalized:
        values = _percentages(messages, r"carga de la cpu\s+([0-9]+(?:[.,][0-9]+)?)%")
        return _metric_problem("CPU", values)
    if "temperatura" in title_normalized:
        values = _percentages(messages, r"temperatura[^0-9]*([0-9]+(?:[.,][0-9]+)?)")
        return _metric_problem("Temperatura del disco", values, suffix="ºC")
    if "inicio de sesi" in title_normalized:
        for message in messages:
            match = re.search(r"([0-9]+)\s+intentos?", message, flags=re.IGNORECASE)
            if match:
                return f"{match.group(1)} intentos de inicio de sesión fallidos"
    return title


def _percentages(messages: list[str], pattern: str) -> list[float]:
    values: list[float] = []
    for message in messages:
        match = re.search(pattern, message, flags=re.IGNORECASE)
        if match:
            try:
                values.append(float(match.group(1).replace(",", ".")))
            except ValueError:
                pass
    return values


def _metric_problem(label: str, values: list[float], *, suffix: str = "%") -> str:
    if not values:
        return label
    low, high = min(values), max(values)
    if len(values) > 1 and high - low >= 0.5:
        return f"{label} {high:.0f}-{low:.0f}{suffix}"
    return f"{label} {values[0]:.2f}{suffix}"


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _madrid_timezone(month: int):
    try:
        return ZoneInfo("Europe/Madrid")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=_madrid_month_start_offset(month)))


def _validate_applied_patch_dates(
    report: MonthlyReportModel, selection: ReportSelection
) -> None:
    for patch_id in selection.applied_patch_ids:
        value = selection.applied_patch_dates.get(patch_id)
        if not value:
            raise ValueError(
                "Indica la fecha real de cada actualizacion marcada como aplicada."
            )
        try:
            applied_date = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(
                "La fecha de aplicacion de una actualizacion no es valida."
            ) from exc
        if applied_date.year != report.report_year or applied_date.month != report.report_month:
            raise ValueError(
                "Las actualizaciones aplicadas deben tener una fecha dentro del mes del informe."
            )


def suggested_applied_patch_date(patch_id: str, year: int, month: int) -> str:
    """Genera una fecha estable del 1 al 30 para una aplicacion sin fecha.

    Se usa SHA-256 en lugar de ``random`` para que el mismo parche no cambie de
    fecha al guardar o recargar el borrador. Febrero y los meses cortos nunca
    reciben un dia imposible.
    """
    max_day = min(30, calendar.monthrange(year, month)[1])
    digest = hashlib.sha256(
        f"{patch_id}\x1f{year:04d}-{month:02d}".encode("utf-8")
    ).digest()
    day = int.from_bytes(digest[:4], "big") % max_day + 1
    return date(year, month, day).isoformat()


def parse_manual_reboots(value: str) -> list[dict[str, str]]:
    """Convierte filas manuales o un bloque copiado de Atera en reinicios.

    Atera copia algunas rejillas por columnas: primero aparecen todos los
    nombres y despues los detalles de cada equipo. La primera fecha de cada
    bloque corresponde al ultimo reinicio y se asocia al nombre por posicion.
    """
    lines = [
        (line_number, raw_line.strip())
        for line_number, raw_line in enumerate(value.splitlines(), start=1)
        if raw_line.strip()
    ]
    if not lines:
        return []

    if not any("|" in line for _, line in lines):
        return _parse_atera_reboot_copy(lines)

    rows: list[dict[str, str]] = []
    for line_number, raw_line in lines:
        if "|" not in raw_line:
            raise ValueError(
                "No mezcles el bloque copiado de Atera con filas separadas por |."
            )
        columns = [part.strip() for part in raw_line.split("|", 3)]
        columns.extend([""] * (4 - len(columns)))
        device_name, reboot_date, status, observations = columns
        if not device_name:
            raise ValueError(f"Falta el nombre del equipo en el reinicio de la linea {line_number}.")
        if reboot_date:
            reboot_date = _normalize_manual_date(reboot_date, line_number)
        rows.append(
            {
                "device_name": device_name,
                "reboot_date": reboot_date,
                "status": status or "Pendiente de reinicio",
                "observations": observations,
                "source": (
                    "atera"
                    if observations.casefold() == "último reinicio indicado por atera"
                    else "manual"
                ),
            }
        )
    if len(rows) > 500:
        raise ValueError("No se pueden registrar mas de 500 reinicios en un informe.")
    return rows


_ATERA_ENGLISH_DATE_RE = re.compile(
    r"^(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\.?\s+"
    r"(?P<day>\d{1,2}),\s+(?P<year>\d{4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:am|pm))?",
    re.IGNORECASE,
)
_ATERA_SPANISH_DATE_RE = re.compile(
    r"^(?P<day>\d{1,2})\s+(?P<month>ene|feb|mar|abr|may|jun|jul|ago|sep|sept|oct|nov|dic)\.?"
    r",?\s+(?P<year>\d{4})",
    re.IGNORECASE,
)
_ATERA_NUMERIC_DATE_RE = re.compile(
    r"^(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4})(?:\s|$)"
)
_ATERA_DATE_FRAGMENT_RE = re.compile(
    r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|"
    r"\d{1,2}\s+(?:ene|feb|mar|abr|may|jun|jul|ago|sep|sept|oct|nov|dic)\.?,?\s+\d{4}|"
    r"(?:jan|ene|feb|mar|apr|abr|may|jun|jul|aug|ago|sep|sept|oct|nov|dec|dic)\.?\s+"
    r"\d{1,2},\s+\d{4})",
    re.IGNORECASE,
)
_ATERA_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_ATERA_MONTHS_ES = {
    "ene": 1,
    "feb": 2,
    "mar": 3,
    "abr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dic": 12,
}
_ATERA_COPY_HEADERS = {
    "agent name",
    "device name",
    "equipo",
    "nombre",
    "nombre del agente",
    "nombre del dispositivo",
}
_ATERA_DETAIL_VALUES = {
    "en linea",
    "en línea",
    "online",
    "offline",
    "desconectado",
    "desconectada",
    "pc",
    "servidor",
    "server",
    "mac",
}


def _parse_atera_reboot_copy(lines: list[tuple[int, str]]) -> list[dict[str, str]]:
    first_detail_index = next(
        (index for index, (_, line) in enumerate(lines) if _looks_like_atera_detail(line)),
        None,
    )

    if first_detail_index is None:
        names_and_dates = [
            (line, "") for _, line in lines if not _is_atera_copy_header(line)
        ]
    else:
        device_names = [
            line
            for _, line in lines[:first_detail_index]
            if not _is_atera_copy_header(line)
        ]
        if len(device_names) > 1:
            # Copia por columnas: los nombres estan juntos al principio y las
            # fechas principales aparecen despues en el mismo orden.
            reboot_dates = [
                parsed
                for _, line in lines
                if (parsed := _parse_atera_primary_date(line)) is not None
            ]
            names_and_dates = [
                (device_name, reboot_dates[index] if index < len(reboot_dates) else "")
                for index, device_name in enumerate(device_names)
            ]
        else:
            # Copia fila a fila: cada nombre aparece justo antes de la fecha
            # principal de ese equipo.
            names_and_dates = []
            for index, (_, line) in enumerate(lines):
                parsed = _parse_atera_primary_date(line)
                if parsed is None or index == 0:
                    continue
                previous = lines[index - 1][1]
                if not _looks_like_atera_detail(previous) and not _is_atera_copy_header(previous):
                    names_and_dates.append((previous, parsed))

    unique_items: list[tuple[str, str]] = []
    seen: set[str] = set()
    for device_name, reboot_date in names_and_dates:
        key = device_name.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique_items.append((device_name, reboot_date))

    if not unique_items:
        raise ValueError(
            "No se han podido detectar nombres de equipo en el texto copiado de Atera."
        )
    if len(unique_items) > 500:
        raise ValueError("No se pueden registrar mas de 500 reinicios en un informe.")

    return [
        {
            "device_name": device_name,
            "reboot_date": reboot_date,
            "status": "Pendiente de reinicio",
            "observations": "Último reinicio indicado por Atera",
            "source": "atera",
        }
        for device_name, reboot_date in unique_items
    ]


def _parse_atera_primary_date(value: str) -> str | None:
    match = _ATERA_ENGLISH_DATE_RE.search(value)
    if match is not None:
        month = _ATERA_MONTHS[match.group("month").lower()]
    else:
        match = _ATERA_SPANISH_DATE_RE.search(value)
        if match is not None:
            month = _ATERA_MONTHS_ES[match.group("month").lower()]
        else:
            match = _ATERA_NUMERIC_DATE_RE.search(value)
            if match is None:
                return None
            month = int(match.group("month"))
    return date(int(match.group("year")), month, int(match.group("day"))).isoformat()


def _looks_like_atera_detail(value: str) -> bool:
    normalized = value.strip().casefold()
    return bool(
        _ATERA_ENGLISH_DATE_RE.search(value)
        or _ATERA_SPANISH_DATE_RE.search(value)
        or _ATERA_NUMERIC_DATE_RE.search(value)
        or _ATERA_DATE_FRAGMENT_RE.search(value)
        or normalized in _ATERA_DETAIL_VALUES
        or re.fullmatch(r"\d+(?:[.,]\d+)?", normalized)
        or re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}", normalized)
        or normalized.startswith(("microsoft ", "windows ", "macos ", "linux "))
    )


def _is_atera_copy_header(value: str) -> bool:
    return value.strip().casefold() in _ATERA_COPY_HEADERS


def _normalize_manual_date(value: str, line_number: int) -> str:
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            pass
    raise ValueError(
        f"La fecha del reinicio de la linea {line_number} debe usar AAAA-MM-DD o DD/MM/AAAA."
    )


def _validate_manual_reboot_dates(
    report: MonthlyReportModel, selection: ReportSelection
) -> None:
    report_end = date(
        report.report_year,
        report.report_month,
        calendar.monthrange(report.report_year, report.report_month)[1],
    )
    for item in selection.manual_reboots:
        value = item.get("reboot_date")
        if not value:
            continue
        reboot_date = date.fromisoformat(value)
        if reboot_date > report_end:
            raise ValueError(
                "La fecha del ultimo reinicio no puede ser posterior al mes del informe."
            )
