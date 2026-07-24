from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import CompanyModel
from app.services.monthly_report_docx import generate_monthly_report_docx
from app.services.monthly_reports import (
    ReportClosedError,
    ReportSelection,
    build_monthly_report_data,
    close_monthly_report,
    get_frozen_report_data,
    get_monthly_report,
    get_report_content,
    get_report_selection,
    parse_manual_reboots,
    reopen_monthly_report,
    save_monthly_report,
    suggested_applied_patch_date,
    validate_period,
)

router = APIRouter(prefix="/reports")


@router.get("", response_class=HTMLResponse)
async def reports_index(
    request: Request,
    company_id: str | None = None,
    year: int | None = None,
    month: int | None = None,
    saved: bool = False,
    closed: bool = False,
    reopened: bool = False,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    today = date.today()
    selected_year = year or today.year
    selected_month = month or today.month
    try:
        validate_period(selected_year, selected_month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    companies = list(db.scalars(select(CompanyModel).order_by(CompanyModel.name)).all())
    selected_company = next((item for item in companies if item.id == company_id), None)
    if company_id and selected_company is None:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")

    report = None
    report_data = None
    selection = ReportSelection()
    report_content = None
    suggested_patch_dates: dict[str, str] = {}
    if selected_company is not None:
        report = get_monthly_report(db, selected_company.id, selected_year, selected_month)
        if report and report.status == "closed":
            report_data = get_frozen_report_data(db, report)
            if report_data is None:
                raise HTTPException(status_code=500, detail="El informe cerrado no contiene su instantánea")
        else:
            report_data = build_monthly_report_data(
                db,
                selected_company.id,
                selected_year,
                selected_month,
                pending_reboots_path=get_settings().pending_reboots_path,
            )
            selection = get_report_selection(db, report, report_data)
            suggested_patch_dates = {
                item.id: suggested_applied_patch_date(item.id, selected_year, selected_month)
                for item in report_data.applied_patch_candidates
            }
        report_content = get_report_content(db, report)

    notice = None
    if closed:
        notice = (
            "success",
            "Version cerrada. Los datos no cambiaran hasta que decidas reabrir el informe.",
        )
    elif reopened:
        notice = (
            "info",
            "Informe reabierto. Ya puedes incorporar los datos nuevos y cerrar otra version.",
        )
    elif saved:
        notice = ("success", "Borrador y selección guardados correctamente.")

    return request.app.state.templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={
            "request": request,
            "active_nav": "reports",
            "source": "database",
            "companies": companies,
            "selected_company": selected_company,
            "selected_year": selected_year,
            "selected_month": selected_month,
            "report": report,
            "report_content": report_content,
            "report_data": report_data,
            "selection": selection,
            "notice": notice,
            "suggested_applied_patch_dates": suggested_patch_dates,
        },
    )


@router.post("/{company_id}/{year}/{month}")
async def update_report(
    request: Request,
    company_id: str,
    year: int,
    month: int,
    action: str = Form(default="save"),
    prepared_by: str = Form(default=""),
    visits: str = Form(default=""),
    observations: str = Form(default=""),
    conclusions: str = Form(default=""),
    manual_reboots_text: str = Form(default=""),
    selected_alert_ids: list[str] = Form(default=[]),
    selected_patch_ids: list[str] = Form(default=[]),
    selected_applied_patch_ids: list[str] = Form(default=[]),
    selected_offline_device_ids: list[str] = Form(default=[]),
    selected_legacy_device_ids: list[str] = Form(default=[]),
    selected_reboot_device_ids: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    company = db.get(CompanyModel, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")
    form_data = await request.form()
    alert_classifications = _dynamic_form_values(
        form_data, "alert_classification__", {"problem", "false_positive"}
    )
    patch_statuses = _dynamic_form_values(
        form_data, "patch_status__", {"available", "update", "urgent", "error", "applied"}
    )
    applied_patch_dates = _dynamic_form_values(
        form_data, "applied_patch_date__"
    )
    try:
        validate_period(year, month)
        for patch_id in selected_applied_patch_ids:
            applied_patch_dates.setdefault(
                patch_id, suggested_applied_patch_date(patch_id, year, month)
            )
        selection = ReportSelection(
            alert_ids=set(selected_alert_ids),
            alert_classifications={
                key: value for key, value in alert_classifications.items() if key in selected_alert_ids
            },
            patch_ids=set(selected_patch_ids),
            patch_statuses={
                key: value for key, value in patch_statuses.items() if key in selected_patch_ids
            },
            applied_patch_ids=set(selected_applied_patch_ids),
            applied_patch_dates={
                key: value
                for key, value in applied_patch_dates.items()
                if key in selected_applied_patch_ids
            },
            offline_device_ids=set(selected_offline_device_ids),
            legacy_device_ids=set(selected_legacy_device_ids),
            reboot_device_ids=set(selected_reboot_device_ids),
            manual_reboots=parse_manual_reboots(manual_reboots_text),
        )
        if action == "reopen":
            report = get_monthly_report(db, company_id, year, month)
            if report is None:
                raise HTTPException(status_code=404, detail="Informe no encontrado")
            reopen_monthly_report(db, report)
            location = (
                f"/reports?company_id={quote(company_id, safe='')}&year={year}"
                f"&month={month}&reopened=true"
            )
            return RedirectResponse(location, status_code=303)
        report = save_monthly_report(
            db,
            company_id,
            year,
            month,
            prepared_by=prepared_by,
            visits=visits,
            observations=observations,
            conclusions=conclusions,
            selection=selection,
        )
        query_result = "saved=true"
        if action == "close":
            data = build_monthly_report_data(
                db,
                company_id,
                year,
                month,
                pending_reboots_path=get_settings().pending_reboots_path,
            )
            close_monthly_report(db, report, company.name, data, selection)
            query_result = "closed=true"
    except ReportClosedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    location = (
        f"/reports?company_id={quote(company_id, safe='')}&year={year}&month={month}&{query_result}"
    )
    return RedirectResponse(location, status_code=303)


def _dynamic_form_values(
    form_data,
    prefix: str,
    allowed: set[str] | None = None,
) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in form_data.multi_items():
        if not key.startswith(prefix):
            continue
        item_id = key.removeprefix(prefix)
        text = str(value).strip()
        if item_id and text and (allowed is None or text in allowed):
            values[item_id] = text
    return values


@router.get("/{company_id}/{year}/{month}/word")
async def download_report_word(
    company_id: str,
    year: int,
    month: int,
    db: Session = Depends(get_db),
) -> FileResponse:
    company = db.get(CompanyModel, company_id)
    report = get_monthly_report(db, company_id, year, month)
    if company is None or report is None:
        raise HTTPException(status_code=404, detail="Informe no encontrado")
    if report.status != "closed":
        raise HTTPException(status_code=409, detail="Cierra el mes antes de generar el Word")
    frozen = get_frozen_report_data(db, report)
    if frozen is None:
        raise HTTPException(status_code=500, detail="El informe cerrado no contiene su instantánea")
    settings = get_settings()
    try:
        output_path = generate_monthly_report_docx(
            frozen,
            settings.monthly_report_template_path,
            settings.monthly_reports_path,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return FileResponse(
        output_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{company.name}.{month:02d}.{year}.docx",
    )
