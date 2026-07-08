from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.config import get_settings
from app.services.data_provider import get_dashboard_data

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    data = await get_dashboard_data(get_settings())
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
        },
    )
