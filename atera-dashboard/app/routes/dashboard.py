from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services.runtime_data import get_dashboard_or_provider
from app.services.sync_service import sync_current_data
from app.services.sync_status import get_sync_status

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    settings = get_settings()
    data = await get_dashboard_or_provider(db, settings)
    sync_status = get_sync_status(db, settings.sync_stale_after_minutes)
    sync_state = request.query_params.get("sync")
    notice = None
    if sync_state == "ok":
        notice = ("success", "Sincronizacion completada.")
    elif sync_state == "mock":
        notice = ("warning", "Sincronizacion completada usando datos simulados.")
    elif sync_state == "error":
        notice = ("danger", request.query_params.get("message", "Error al sincronizar."))
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "request": request,
            "active_nav": "dashboard",
            "companies": data.companies,
            "source": data.source,
            "warning": data.warning,
            "total_open_alerts": sum(company.open_alerts for company in data.companies),
            "total_critical_alerts": sum(company.critical_alerts for company in data.companies),
            "total_warning_alerts": sum(company.high_alerts + company.medium_alerts for company in data.companies),
            "total_info_alerts": sum(company.low_alerts for company in data.companies),
            "notice": notice,
            "sync_status": sync_status,
        },
    )


@router.post("/sync")
async def sync_dashboard(db: Session = Depends(get_db)) -> RedirectResponse:
    result = await sync_current_data(db)
    if not result.success:
        return RedirectResponse(url="/?sync=error", status_code=303)
    sync_state = "mock" if result.source in {"mock", "atera_fallback"} else "ok"
    return RedirectResponse(url=f"/?sync={sync_state}", status_code=303)
