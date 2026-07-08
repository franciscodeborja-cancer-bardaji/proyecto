from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.config import get_settings
from app.services.alert_grouping import group_alerts
from app.services.data_provider import get_dashboard_data

router = APIRouter(prefix="/companies")


@router.get("", response_class=HTMLResponse)
async def companies_index(request: Request) -> HTMLResponse:
    data = await get_dashboard_data(get_settings())
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "request": request,
            "active_nav": "companies",
            "companies": data.companies,
            "source": data.source,
            "warning": data.warning,
            "total_open_alerts": sum(company.open_alerts for company in data.companies),
            "total_critical_alerts": sum(company.critical_alerts for company in data.companies),
            "total_pending_patches": sum(company.pending_patches for company in data.companies),
            "total_pending_reboots": sum(company.pending_reboots for company in data.companies),
        },
    )


@router.get("/{company_id}", response_class=HTMLResponse)
async def company_detail(request: Request, company_id: str) -> HTMLResponse:
    data = await get_dashboard_data(get_settings())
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
    for alert in alerts:
        if alert.status == "open" and alert.severity == "critical":
            items.append(
                {
                    "kind": "Alerta crítica",
                    "target": alert.device_name,
                    "detail": alert.title,
                    "severity": "low",
                }
            )

    for device in devices:
        if device.pending_patches >= 5:
            items.append(
                {
                    "kind": "Parches urgentes",
                    "target": device.name,
                    "detail": f"{device.pending_patches} parches pendientes",
                    "severity": "high",
                }
            )
        if device.pending_reboot:
            items.append(
                {
                    "kind": "Reinicio pendiente",
                    "target": device.name,
                    "detail": "Requiere reinicio para completar cambios",
                    "severity": "medium",
                }
            )
        if device.status.lower() == "offline":
            items.append(
                {
                    "kind": "Equipo offline",
                    "target": device.name,
                    "detail": device.last_seen or "Sin última conexión disponible",
                    "severity": "low",
                }
            )

    for group in grouped_alerts:
        if group.count >= 3 and group.status == "open" and group.alert_type != "Disponibilidad":
            items.append(
                {
                    "kind": "Alerta repetida",
                    "target": group.device_name,
                    "detail": f"{group.count} ocurrencias de {group.alert_type}",
                    "severity": group.severity_max,
                }
            )

    return items
