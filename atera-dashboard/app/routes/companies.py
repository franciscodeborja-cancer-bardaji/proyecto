from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services.alert_grouping import group_alerts
from app.services.runtime_data import get_dashboard_or_provider

router = APIRouter(prefix="/companies")


@router.get("", response_class=HTMLResponse)
async def companies_index(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    data = await get_dashboard_or_provider(db, get_settings())
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="companies.html",
        context={
            "request": request,
            "active_nav": "companies",
            "companies": data.companies,
            "source": data.source,
            "warning": data.warning,
        },
    )


@router.get("/{company_id}", response_class=HTMLResponse)
async def company_detail(
    request: Request, company_id: str, db: Session = Depends(get_db)
) -> HTMLResponse:
    data = await get_dashboard_or_provider(db, get_settings())
    company = next((item for item in data.companies if item.id == company_id), None)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    company_alerts = [alert for alert in data.alerts if alert.company_id == company_id]
    company_devices = [device for device in data.devices if device.company_id == company_id]
    grouped_alerts = group_alerts(company_alerts)
    action_items = _build_action_items(company_alerts, company_devices, grouped_alerts)

    return request.app.state.templates.TemplateResponse(
        request=request,
        name="company_detail.html",
        context={
            "request": request,
            "active_nav": "companies",
            "company": company,
            "alerts": company_alerts,
            "devices": company_devices,
            "grouped_alerts": grouped_alerts,
            "action_items": action_items,
            "source": data.source,
            "warning": data.warning,
            "total_month_alerts": len(company_alerts),
        },
    )


def _build_action_items(alerts, devices, grouped_alerts):
    items = []
    severity_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1, "unknown": 0}

    for group in grouped_alerts:
        if group.status != "open":
            continue
        reasons = []
        if group.severity_max == "critical":
            reasons.append("Critica abierta")
        elif group.severity_max == "high":
            reasons.append("Alerta alta abierta")
        if group.count >= 2:
            reasons.append("Alta recurrencia")
        if group.alert_type == "Disponibilidad":
            reasons.append("Equipo offline")
        if reasons:
            items.append(
                {
                    "target": group.device_name,
                    "alert_type": group.alert_type,
                    "severity": group.severity_max,
                    "count": group.count,
                    "last_seen": group.last_seen,
                    "reason": ", ".join(reasons),
                }
            )

    for device in devices:
        if device.pending_patches >= 5:
            items.append(
                {
                    "target": device.name,
                    "alert_type": "Parches",
                    "severity": "high",
                    "count": device.pending_patches,
                    "last_seen": device.last_seen,
                    "reason": "Parche pendiente",
                }
            )
        if device.pending_reboot:
            items.append(
                {
                    "target": device.name,
                    "alert_type": "Reinicio pendiente",
                    "severity": "medium",
                    "count": 1,
                    "last_seen": device.last_seen,
                    "reason": "Reinicio pendiente",
                }
            )
    return sorted(items, key=lambda item: severity_rank.get(item["severity"], 0), reverse=True)
