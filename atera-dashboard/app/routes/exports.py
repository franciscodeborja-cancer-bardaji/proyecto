import csv
from io import StringIO

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SyncRunModel
from app.services.alert_grouping import group_alerts
from app.services.dashboard_data import get_dashboard_data
from app.services.datetime_utils import datetime_to_iso


router = APIRouter()


def _csv_response(filename: str, headers: list[str], rows: list[list[object]]) -> Response:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    return Response(
        content="\ufeff" + output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exports", response_class=HTMLResponse)
async def exports_index(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="exports.html",
        context={
            "request": request,
            "active_nav": "exports",
            "source": "database" if get_dashboard_data(db) else "mock",
        },
    )


@router.get("/exports/alerts.csv")
async def export_alerts(company_id: str | None = None, db: Session = Depends(get_db)) -> Response:
    data = get_dashboard_data(db)
    alerts = data.alerts if data else []
    if company_id:
        alerts = [alert for alert in alerts if alert.company_id == company_id]
    rows = [
        [
            alert.company_name,
            alert.device_name,
            alert.alert_type,
            alert.title,
            alert.severity,
            alert.status,
            alert.created_at,
            alert.last_seen_at or alert.created_at,
        ]
        for alert in alerts
    ]
    return _csv_response(
        "alerts.csv",
        [
            "company_name",
            "device_name",
            "alert_type",
            "title",
            "severity",
            "status",
            "created_at_atera",
            "last_seen_at",
        ],
        rows,
    )


@router.get("/exports/grouped-alerts.csv")
async def export_grouped_alerts(company_id: str | None = None, db: Session = Depends(get_db)) -> Response:
    data = get_dashboard_data(db)
    groups = group_alerts(data.alerts) if data else []
    if company_id:
        groups = [group for group in groups if group.company_id == company_id]
    rows = [
        [
            group.company_name,
            group.device_name,
            group.alert_type,
            group.severity_max,
            group.count,
            group.first_seen,
            group.last_seen,
            group.status,
        ]
        for group in groups
    ]
    return _csv_response(
        "grouped-alerts.csv",
        [
            "company_name",
            "device_name",
            "alert_type",
            "severity_max",
            "count",
            "first_seen",
            "last_seen",
            "status",
        ],
        rows,
    )


@router.get("/exports/companies-summary.csv")
async def export_companies_summary(db: Session = Depends(get_db)) -> Response:
    data = get_dashboard_data(db)
    companies = data.companies if data else []
    rows = [
        [
            company.name,
            company.status,
            company.priority_score,
            company.open_alerts,
            company.critical_alerts,
            company.high_alerts,
            company.medium_alerts,
            company.low_alerts,
            company.affected_devices,
            company.pending_patches,
            company.pending_reboots if company.pending_reboots is not None else "",
        ]
        for company in companies
    ]
    return _csv_response(
        "companies-summary.csv",
        [
            "company_name",
            "status",
            "priority_score",
            "open_alerts",
            "critical_alerts",
            "high_alerts",
            "medium_alerts",
            "low_alerts",
            "affected_devices",
            "pending_patches",
            "pending_reboots",
        ],
        rows,
    )


@router.get("/exports/sync-runs.csv")
async def export_sync_runs(db: Session = Depends(get_db)) -> Response:
    runs = list(db.scalars(select(SyncRunModel).order_by(SyncRunModel.id.desc())).all())
    rows = [
        [
            run.source,
            datetime_to_iso(run.started_at) or "",
            datetime_to_iso(run.finished_at) or "",
            run.success,
            run.customers_count,
            run.devices_count,
            run.alerts_count,
            run.error_message or "",
        ]
        for run in runs
    ]
    return _csv_response(
        "sync-runs.csv",
        [
            "source",
            "started_at",
            "finished_at",
            "success",
            "customers_count",
            "devices_count",
            "alerts_count",
            "error_message",
        ],
        rows,
    )
