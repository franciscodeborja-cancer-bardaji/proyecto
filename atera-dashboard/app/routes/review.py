from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services.alert_grouping import group_alerts
from app.services.review_service import REVIEW_STATUSES, get_review_state_map
from app.services.runtime_data import get_dashboard_or_provider


router = APIRouter()


@router.get("/review", response_class=HTMLResponse)
async def review_index(
    request: Request,
    status: str | None = None,
    company_id: str | None = None,
    severity: str | None = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    data = await get_dashboard_or_provider(db, get_settings())
    groups = group_alerts(data.alerts, get_review_state_map(db))
    groups = [group for group in groups if group.status == "open"]
    if status in REVIEW_STATUSES:
        groups = [group for group in groups if group.review_status == status]
    if company_id:
        groups = [group for group in groups if group.company_id == company_id]
    if severity in {"critical", "high", "medium", "low", "unknown"}:
        groups = [group for group in groups if group.severity_max == severity]
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="review.html",
        context={
            "request": request,
            "active_nav": "review",
            "source": data.source,
            "groups": groups,
            "companies": data.companies,
            "review_statuses": REVIEW_STATUSES,
            "selected_status": status or "",
            "selected_company_id": company_id or "",
            "selected_severity": severity or "",
        },
    )
