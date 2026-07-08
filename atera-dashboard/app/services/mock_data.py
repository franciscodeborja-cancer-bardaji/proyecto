from datetime import UTC, datetime, timedelta

from app.schemas import Alert, Company, DashboardData, Device
from app.services.scoring import (
    calculate_priority_score,
    has_affected_servers,
    status_from_score,
)


COMPANY_NAMES = [
    "Empresa Alfa, S.L.",
    "Comercial Beta, S.A.",
    "Gamma Servicios",
    "Delta Consulting",
    "Epsilon Tech",
    "Zeta Industrial",
    "Eta Soluciones",
    "Theta Group",
    "Iota Partners",
]


def get_mock_dashboard_data() -> DashboardData:
    now = datetime.now(UTC).replace(microsecond=0)
    devices = _mock_devices()
    alerts = _mock_alerts(now)
    companies = _build_companies(devices, alerts, now)
    return DashboardData(
        companies=sorted(companies, key=lambda company: company.priority_score, reverse=True),
        devices=devices,
        alerts=sorted(alerts, key=lambda alert: alert.created_at, reverse=True),
        source="mock",
    )


def _mock_devices() -> list[Device]:
    return [
        Device(id="dev-alfa-srv-01", company_id="company-1", name="ALFA-SRV-01", device_type="server", os="Windows Server 2022", ip="10.10.1.10", last_seen="Hace 5 min", status="online", pending_patches=4, pending_reboot=True),
        Device(id="dev-alfa-pc-12", company_id="company-1", name="ALFA-PC-12", device_type="pc", os="Windows 11 Pro", ip="10.10.1.112", last_seen="Hace 12 min", status="online", pending_patches=1),
        Device(id="dev-beta-srv-02", company_id="company-2", name="BETA-SRV-02", device_type="server", os="Windows Server 2019", ip="10.20.2.20", last_seen="Hace 1 h", status="online", pending_patches=6, pending_reboot=True),
        Device(id="dev-beta-lap-03", company_id="company-2", name="BETA-LAP-03", device_type="laptop", os="Windows 11 Pro", ip="10.20.2.63", last_seen="Hace 2 h", status="online"),
        Device(id="dev-gamma-srv-01", company_id="company-3", name="GAMMA-SRV-01", device_type="server", os="Windows Server 2022", ip="10.30.3.10", last_seen="Hace 3 min", status="online", pending_patches=1),
        Device(id="dev-gamma-pc-07", company_id="company-3", name="GAMMA-PC-07", device_type="pc", os="Windows 10 Pro", ip="10.30.3.77", last_seen="Hace 21 min", status="online"),
        Device(id="dev-delta-fw-01", company_id="company-4", name="DELTA-PC-04", device_type="pc", os="Windows 11 Pro", ip="10.40.4.44", last_seen="Hace 15 min", status="online"),
        Device(id="dev-delta-lap-08", company_id="company-4", name="DELTA-LAP-08", device_type="laptop", os="Windows 11 Pro", ip="10.40.4.88", last_seen="Hace 7 min", status="online"),
        Device(id="dev-epsilon-srv-01", company_id="company-5", name="EPSILON-SRV-01", device_type="server", os="Windows Server 2019", ip="10.50.5.10", last_seen="Hace 4 h", status="offline", pending_patches=8, pending_reboot=True),
        Device(id="dev-epsilon-pc-31", company_id="company-5", name="EPSILON-PC-31", device_type="pc", os="Windows 11 Pro", ip="10.50.5.131", last_seen="Hace 10 min", status="online", pending_patches=2),
        Device(id="dev-zeta-srv-03", company_id="company-6", name="ZETA-SRV-03", device_type="server", os="Windows Server 2016", ip="10.60.6.30", last_seen="Hace 30 min", status="online", pending_patches=9, pending_reboot=True),
        Device(id="dev-zeta-pc-17", company_id="company-6", name="ZETA-PC-17", device_type="pc", os="Windows 10 Pro", ip="10.60.6.117", last_seen="Hace 35 min", status="online"),
        Device(id="dev-eta-srv-01", company_id="company-7", name="ETA-SRV-01", device_type="server", os="Windows Server 2022", ip="10.70.7.10", last_seen="Hace 8 min", status="online"),
        Device(id="dev-eta-pc-05", company_id="company-7", name="ETA-PC-05", device_type="pc", os="Windows 11 Pro", ip="10.70.7.55", last_seen="Hace 11 min", status="online"),
        Device(id="dev-theta-srv-01", company_id="company-8", name="THETA-SRV-01", device_type="server", os="Windows Server 2022", ip="10.80.8.10", last_seen="Hace 6 min", status="online", pending_patches=2),
        Device(id="dev-theta-lap-18", company_id="company-8", name="THETA-LAP-18", device_type="laptop", os="Windows 11 Pro", ip="10.80.8.118", last_seen="Hace 25 min", status="online"),
        Device(id="dev-iota-pc-01", company_id="company-9", name="IOTA-PC-01", device_type="pc", os="Windows 11 Pro", ip="10.90.9.11", last_seen="Hace 9 min", status="online"),
    ]


def _mock_alerts(now: datetime) -> list[Alert]:
    alert_specs = [
        ("company-1", "Empresa Alfa, S.L.", "dev-alfa-srv-01", "ALFA-SRV-01", "Parches urgentes", "Parches críticos de Microsoft pendientes", "high", "open", 22),
        ("company-1", "Empresa Alfa, S.L.", "dev-alfa-srv-01", "ALFA-SRV-01", "Reinicio pendiente", "Reinicio pendiente tras instalación de parches", "medium", "open", 38),
        ("company-1", "Empresa Alfa, S.L.", "dev-alfa-pc-12", "ALFA-PC-12", "Microsoft Defender", "Amenaza bloqueada por Microsoft Defender", "high", "open", 74),
        ("company-2", "Comercial Beta, S.A.", "dev-beta-srv-02", "BETA-SRV-02", "Disco bajo", "Unidad C: por debajo del 10% de espacio libre", "critical", "open", 18),
        ("company-2", "Comercial Beta, S.A.", "dev-beta-srv-02", "BETA-SRV-02", "CPU alta", "Uso de CPU superior al 90% durante 20 minutos", "high", "open", 44),
        ("company-2", "Comercial Beta, S.A.", "dev-beta-srv-02", "BETA-SRV-02", "Intentos fallidos de inicio de sesión", "Múltiples errores de autenticación RDP", "high", "open", 61),
        ("company-2", "Comercial Beta, S.A.", "dev-beta-srv-02", "BETA-SRV-02", "Intentos fallidos de inicio de sesión", "Múltiples errores de autenticación RDP", "high", "open", 81),
        ("company-2", "Comercial Beta, S.A.", "dev-beta-lap-03", "BETA-LAP-03", "Microsoft Defender", "Definiciones de seguridad desactualizadas", "medium", "open", 130),
        ("company-3", "Gamma Servicios", "dev-gamma-srv-01", "GAMMA-SRV-01", "Parches pendientes", "Actualizaciones acumulativas pendientes", "medium", "open", 260),
        ("company-4", "Delta Consulting", "dev-delta-lap-08", "DELTA-LAP-08", "Microsoft Defender", "Análisis programado completado con advertencia", "low", "resolved", 560),
        ("company-5", "Epsilon Tech", "dev-epsilon-srv-01", "EPSILON-SRV-01", "Equipo offline", "Servidor sin conexión desde hace más de 4 horas", "critical", "open", 12),
        ("company-5", "Epsilon Tech", "dev-epsilon-srv-01", "EPSILON-SRV-01", "Parches urgentes", "Parches críticos pendientes en servidor", "critical", "open", 31),
        ("company-5", "Epsilon Tech", "dev-epsilon-srv-01", "EPSILON-SRV-01", "Reinicio pendiente", "Reinicio pendiente en servidor productivo", "high", "open", 48),
        ("company-5", "Epsilon Tech", "dev-epsilon-pc-31", "EPSILON-PC-31", "Disco bajo", "Unidad D: por debajo del 15% de espacio libre", "medium", "open", 91),
        ("company-6", "Zeta Industrial", "dev-zeta-srv-03", "ZETA-SRV-03", "Parches urgentes", "Servidor con parches críticos acumulados", "critical", "open", 16),
        ("company-6", "Zeta Industrial", "dev-zeta-srv-03", "ZETA-SRV-03", "Intentos fallidos de inicio de sesión", "Múltiples errores de autenticación contra administrador", "critical", "open", 24),
        ("company-6", "Zeta Industrial", "dev-zeta-srv-03", "ZETA-SRV-03", "Intentos fallidos de inicio de sesión", "Múltiples errores de autenticación contra administrador", "critical", "open", 36),
        ("company-6", "Zeta Industrial", "dev-zeta-srv-03", "ZETA-SRV-03", "Intentos fallidos de inicio de sesión", "Múltiples errores de autenticación contra administrador", "critical", "open", 52),
        ("company-6", "Zeta Industrial", "dev-zeta-pc-17", "ZETA-PC-17", "CPU alta", "CPU sostenida por encima del 85%", "medium", "open", 210),
        ("company-7", "Eta Soluciones", "dev-eta-pc-05", "ETA-PC-05", "CPU alta", "Uso elevado puntual de CPU", "low", "resolved", 840),
        ("company-8", "Theta Group", "dev-theta-srv-01", "THETA-SRV-01", "Parches pendientes", "Parches importantes pendientes", "medium", "open", 115),
        ("company-8", "Theta Group", "dev-theta-lap-18", "THETA-LAP-18", "Equipo offline", "Portátil sin conexión desde ayer", "medium", "open", 980),
    ]

    alerts: list[Alert] = []
    for index, spec in enumerate(alert_specs, start=1):
        company_id, company_name, device_id, device_name, alert_type, title, severity, status, minutes = spec
        created_at = (now - timedelta(minutes=minutes)).isoformat()
        alerts.append(
            Alert(
                id=f"mock-alert-{index}",
                company_id=company_id,
                company_name=company_name,
                device_id=device_id,
                device_name=device_name,
                alert_type=alert_type,
                title=title,
                severity=severity,
                status=status,
                created_at=created_at,
                raw={"mock": True},
            )
        )
    return alerts


def _build_companies(devices: list[Device], alerts: list[Alert], now: datetime) -> list[Company]:
    companies: list[Company] = []
    for index, name in enumerate(COMPANY_NAMES, start=1):
        company_id = f"company-{index}"
        company_devices = [device for device in devices if device.company_id == company_id]
        company_alerts = [alert for alert in alerts if alert.company_id == company_id]
        open_alerts = [alert for alert in company_alerts if alert.status == "open"]
        affected_device_ids = {alert.device_id or alert.device_name for alert in open_alerts}
        pending_patches = sum(device.pending_patches for device in company_devices)
        pending_reboots = sum(1 for device in company_devices if device.pending_reboot)

        for device in company_devices:
            device_alerts = [
                alert for alert in open_alerts if alert.device_id == device.id or alert.device_name == device.name
            ]
            device.open_alerts = len(device_alerts)
            device.critical_alerts = _count_severity(device_alerts, "critical")
            device.high_alerts = _count_severity(device_alerts, "high")
            device.medium_alerts = _count_severity(device_alerts, "medium")
            device.low_alerts = _count_severity(device_alerts, "low")
            if device_alerts:
                latest = max(device_alerts, key=lambda alert: alert.created_at)
                device.last_alert_text = latest.title

        latest_alert = max(company_alerts, key=lambda alert: alert.created_at, default=None)
        critical_alerts = _count_severity(open_alerts, "critical")
        high_alerts = _count_severity(open_alerts, "high")
        medium_alerts = _count_severity(open_alerts, "medium")
        low_alerts = _count_severity(open_alerts, "low")
        score = calculate_priority_score(
            critical_alerts=critical_alerts,
            high_alerts=high_alerts,
            medium_alerts=medium_alerts,
            low_alerts=low_alerts,
            pending_reboots=pending_reboots,
            pending_patches=pending_patches,
            has_affected_servers=has_affected_servers(company_devices),
        )
        companies.append(
            Company(
                id=company_id,
                name=name,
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
    return companies


def _count_severity(alerts: list[Alert], severity: str) -> int:
    return sum(1 for alert in alerts if alert.severity == severity)


def _minutes_ago(value: str, now: datetime) -> int:
    try:
        created_at = datetime.fromisoformat(value)
    except ValueError:
        return 0
    return max(0, int((now - created_at).total_seconds() / 60))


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
