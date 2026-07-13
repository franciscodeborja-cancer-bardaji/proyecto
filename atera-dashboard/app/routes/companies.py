from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services.alert_grouping import group_alerts
from app.services.review_service import REVIEW_STATUSES, get_review_state_map, save_group_review
from app.services.runtime_data import get_dashboard_or_provider

router = APIRouter(prefix="/companies")


@router.get("", response_class=HTMLResponse)
async def companies_index(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    data = await get_dashboard_or_provider(db, get_settings())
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
            "total_warning_alerts": sum(company.high_alerts + company.medium_alerts for company in data.companies),
            "total_info_alerts": sum(company.low_alerts for company in data.companies),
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
    grouped_alerts = group_alerts(company_alerts, get_review_state_map(db, company_id))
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
            "notice": ("success", "Revision guardada.") if request.query_params.get("review") == "updated" else None,
        },
    )


@router.get("/{company_id}/groups/{grouped_key}/review", response_class=HTMLResponse)
async def review_group_form(
    request: Request,
    company_id: str,
    grouped_key: str,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    data = await get_dashboard_or_provider(db, get_settings())
    company = next((item for item in data.companies if item.id == company_id), None)
    if company is None:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")
    groups = group_alerts(
        [alert for alert in data.alerts if alert.company_id == company_id],
        get_review_state_map(db, company_id),
    )
    group = next((item for item in groups if item.grouped_key == grouped_key), None)
    if group is None:
        raise HTTPException(status_code=404, detail="Agrupacion no encontrada")
    state = get_review_state_map(db, company_id).get(grouped_key)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="review_form.html",
        context={
            "request": request,
            "active_nav": "companies",
            "source": data.source,
            "company": company,
            "group": group,
            "review_state": state,
            "review_statuses": REVIEW_STATUSES,
        },
    )


@router.post("/{company_id}/groups/{grouped_key}/review")
async def save_group_review_route(
    company_id: str,
    grouped_key: str,
    review_status: str = Form(...),
    technician: str = Form(""),
    internal_note: str = Form(""),
    client_note: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if review_status not in REVIEW_STATUSES:
        raise HTTPException(status_code=400, detail="Estado de revision no valido")
    data = await get_dashboard_or_provider(db, get_settings())
    groups = group_alerts([alert for alert in data.alerts if alert.company_id == company_id])
    group = next((item for item in groups if item.grouped_key == grouped_key), None)
    if group is None:
        raise HTTPException(status_code=404, detail="Agrupacion no encontrada")
    save_group_review(
        db,
        grouped_key=group.grouped_key,
        company_id=company_id,
        device_name=group.device_name,
        alert_type=group.alert_type,
        review_status=review_status,
        technician=technician,
        internal_note=internal_note,
        client_note=client_note,
    )
    return RedirectResponse(url=f"/companies/{company_id}?review=updated#by-type", status_code=303)


def _build_action_items(alerts, devices, grouped_alerts):
    items = []
    severity_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1, "unknown": 0}

    for group in grouped_alerts:
        if group.status != "open":
            continue
        if group.alert_type == "Disponibilidad":
            continue
        if group.severity_max in {"critical", "high"} or group.count >= 2:
            plural = "s" if group.count != 1 else ""
            items.append(
                {
                    "target": group.device_name,
                    "detail": f"{group.alert_type}: {group.count} ocurrencia{plural}",
                    "severity": group.severity_max,
                }
            )

    for device in devices:
        if device.pending_patches >= 5:
            items.append(
                {
                    "target": device.name,
                    "detail": f"{device.pending_patches} parches pendientes",
                    "severity": "high",
                }
            )
        if device.pending_reboot:
            items.append(
                {
                    "target": device.name,
                    "detail": "Requiere reinicio para completar cambios",
                    "severity": "medium",
                }
            )
    return sorted(items, key=lambda item: severity_rank.get(item["severity"], 0), reverse=True)
