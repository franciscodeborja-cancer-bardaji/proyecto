from typing import Any, Literal

from pydantic import BaseModel, Field


CompanyStatus = Literal["correcto", "atencion", "critico"]
DeviceType = Literal["server", "pc", "laptop", "unknown"]
Severity = Literal["critical", "high", "medium", "low", "unknown"]
AlertStatus = Literal["open", "resolved", "unknown"]


class Company(BaseModel):
    id: str
    name: str
    status: CompanyStatus
    open_alerts: int = 0
    critical_alerts: int = 0
    high_alerts: int = 0
    medium_alerts: int = 0
    low_alerts: int = 0
    affected_devices: int = 0
    pending_patches: int = 0
    pending_reboots: int | None = None
    last_alert_text: str | None = None
    last_alert_minutes_ago: int | None = None
    last_alert_age_text: str | None = None
    priority_score: int = 0


class Device(BaseModel):
    id: str
    company_id: str
    name: str
    device_type: DeviceType = "unknown"
    os: str | None = None
    ip: str | None = None
    last_seen: str | None = None
    open_alerts: int = 0
    critical_alerts: int = 0
    high_alerts: int = 0
    medium_alerts: int = 0
    low_alerts: int = 0
    status: str = "unknown"
    pending_patches: int = 0
    pending_reboot: bool | None = None
    last_alert_text: str | None = None


class Alert(BaseModel):
    id: str
    company_id: str
    company_name: str
    device_id: str | None = None
    device_name: str
    alert_type: str
    title: str
    severity: Severity = "unknown"
    status: AlertStatus = "unknown"
    created_at: str
    last_seen_at: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class GroupedAlert(BaseModel):
    grouped_key: str = ""
    company_id: str
    company_name: str
    device_name: str
    alert_type: str
    severity_max: Severity
    count: int
    first_seen: str
    last_seen: str
    status: AlertStatus
    review_status: str = "nueva"
    internal_note: str | None = None
    client_note: str | None = None


class DashboardData(BaseModel):
    companies: list[Company]
    devices: list[Device]
    alerts: list[Alert]
    source: Literal["mock", "atera", "atera_fallback", "database"] = "mock"
    warning: str | None = None
