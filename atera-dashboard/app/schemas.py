from datetime import datetime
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
    last_reboot: str | None = None
    os_version: str | None = None
    os_build: str | None = None
    processor: str | None = None
    memory_mb: int | None = None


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
    resolved_at: str | None = None
    last_seen_at: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class DevicePatch(BaseModel):
    company_id: str
    device_id: str
    device_name: str
    name: str
    kb_id: str | None = None
    patch_class: str | None = None
    provider_status: str = "unknown"
    raw: dict[str, Any] = Field(default_factory=dict)


class PendingRebootIn(BaseModel):
    company_id: str = Field(min_length=1, max_length=128)
    device_name: str = Field(min_length=1, max_length=255)
    detected_at: datetime
    pending: bool
    observations: str = Field(default="", max_length=1000)
    source: str = Field(default="powershell", min_length=1, max_length=64)


class PendingRebootReceipt(BaseModel):
    id: int
    status: Literal["created", "updated"]


class GroupedAlert(BaseModel):
    company_id: str
    company_name: str
    device_name: str
    alert_type: str
    severity_max: Severity
    count: int
    first_seen: str
    last_seen: str
    status: AlertStatus


class DashboardData(BaseModel):
    companies: list[Company]
    devices: list[Device]
    alerts: list[Alert]
    patches: list[DevicePatch] = Field(default_factory=list)
    patches_synced_device_ids: list[str] = Field(default_factory=list)
    source: Literal["mock", "atera", "atera_fallback", "database"] = "mock"
    warning: str | None = None
