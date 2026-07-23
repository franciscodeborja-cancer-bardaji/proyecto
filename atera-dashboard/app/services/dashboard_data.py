from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AlertModel, CompanyModel, DeviceModel
from app.schemas import Alert, Company, DashboardData, Device
from app.services.datetime_utils import datetime_to_iso
from app.services.scoring import calculate_priority_score, has_affected_servers, status_from_score


def get_dashboard_data(db: Session) -> DashboardData | None:
    companies_rows = list(db.scalars(select(CompanyModel)).all())
    if not companies_rows:
        return None

    device_rows = list(db.scalars(select(DeviceModel)).all())
    alert_rows = list(db.scalars(select(AlertModel)).all())
    devices = [_to_device(row) for row in device_rows]
    alerts = [_to_alert(row) for row in alert_rows if _is_visible_alert(row)]
    now = datetime.now(UTC)
    companies = _build_companies(companies_rows, devices, alerts, now)
    return DashboardData(
        companies=sorted(companies, key=lambda company: company.priority_score, reverse=True),
        devices=devices,
        alerts=sorted(alerts, key=lambda alert: alert.created_at, reverse=True),
        source="database",
    )


def get_company_detail(company_id: str, db: Session) -> tuple[Company, list[Device], list[Alert]] | None:
    data = get_dashboard_data(db)
    if data is None:
        return None
    company = next((item for item in data.companies if item.id == company_id), None)
    if company is None:
        return None
    return (
        company,
        [device for device in data.devices if device.company_id == company_id],
        [alert for alert in data.alerts if alert.company_id == company_id],
    )


def _to_device(row: DeviceModel) -> Device:
    return Device(
        id=row.id,
        company_id=row.company_id,
        name=row.name,
        device_type=row.device_type if row.device_type in {"server", "pc", "laptop", "unknown"} else "unknown",
        os=row.os,
        ip=row.ip,
        last_seen=datetime_to_iso(row.last_seen),
        status=row.status or "unknown",
        pending_patches=row.pending_patches,
        pending_reboot=row.pending_reboot,
    )


def _to_alert(row: AlertModel) -> Alert:
    created_at = datetime_to_iso(row.created_at_atera or row.last_seen_at) or datetime.now(UTC).isoformat()
    return Alert(
        id=row.external_id or row.id,
        company_id=row.company_id,
        company_name=row.company_name,
        device_id=row.device_id,
        device_name=row.device_name,
        alert_type=row.alert_type,
        title=row.title,
        severity=row.severity if row.severity in {"critical", "high", "medium", "low", "unknown"} else "unknown",
        status=row.status if row.status in {"open", "resolved", "unknown"} else "unknown",
        created_at=created_at,
        last_seen_at=datetime_to_iso(row.last_seen_at),
        raw={},
    )


def _is_visible_alert(row: AlertModel) -> bool:
    """Keep noisy availability probes in history but out of dashboard views."""
    return row.title.strip().casefold() != "machine status unknown"


def _build_companies(
    company_rows: list[CompanyModel], devices: list[Device], alerts: list[Alert], now: datetime
) -> list[Company]:
    result: list[Company] = []
    for row in company_rows:
        company_devices = [device for device in devices if device.company_id == row.id]
        company_alerts = [alert for alert in alerts if alert.company_id == row.id]
        open_alerts = [alert for alert in company_alerts if alert.status == "open"]
        affected_devices = {alert.device_id or alert.device_name for alert in open_alerts}

        for device in company_devices:
            device_alerts = [
                alert
                for alert in open_alerts
                if alert.device_id == device.id or alert.device_name == device.name
            ]
            device.open_alerts = len(device_alerts)
            device.critical_alerts = _count_severity(device_alerts, "critical")
            device.high_alerts = _count_severity(device_alerts, "high")
            device.medium_alerts = _count_severity(device_alerts, "medium")
            device.low_alerts = _count_severity(device_alerts, "low")
            latest = max(device_alerts, key=lambda alert: alert.created_at, default=None)
            device.last_alert_text = latest.title if latest else None

        critical = _count_severity(open_alerts, "critical")
        high = _count_severity(open_alerts, "high")
        medium = _count_severity(open_alerts, "medium")
        low = _count_severity(open_alerts, "low")
        pending_patches = sum(device.pending_patches for device in company_devices)
        pending_reboots = (
            sum(1 for device in company_devices if device.pending_reboot)
            if any(device.pending_reboot is not None for device in company_devices)
            else None
        )
        score = calculate_priority_score(
            critical,
            high,
            medium,
            low,
            pending_reboots or 0,
            pending_patches,
            has_affected_servers(company_devices),
        )
        latest = max(company_alerts, key=lambda alert: alert.created_at, default=None)
        result.append(
            Company(
                id=row.id,
                name=row.name,
                status=status_from_score(score),
                open_alerts=len(open_alerts),
                critical_alerts=critical,
                high_alerts=high,
                medium_alerts=medium,
                low_alerts=low,
                affected_devices=len(affected_devices),
                pending_patches=pending_patches,
                pending_reboots=pending_reboots,
                last_alert_text=latest.title if latest else None,
                last_alert_minutes_ago=_minutes_ago(latest.created_at, now) if latest else None,
                last_alert_age_text=_age_text(_minutes_ago(latest.created_at, now)) if latest else None,
                priority_score=score,
            )
        )
    return result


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
    parts = [f"{days} d"] if days else []
    if hours:
        parts.append(f"{hours} h")
    if mins or not parts:
        parts.append(f"{mins} min")
    return "Hace " + " ".join(parts)
