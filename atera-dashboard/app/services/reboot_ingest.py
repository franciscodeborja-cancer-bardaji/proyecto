"""Persistencia de estados de reinicio recibidos desde PowerShell."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CompanyModel, PendingRebootEventModel
from app.schemas import PendingRebootIn


def store_pending_reboot(
    db: Session, payload: PendingRebootIn
) -> tuple[PendingRebootEventModel, bool]:
    """Crea o actualiza la observacion diaria del equipo de forma idempotente."""
    company = db.get(CompanyModel, payload.company_id)
    if company is None:
        raise ValueError("La empresa indicada no existe en el dashboard.")

    detected_at = payload.detected_at
    if detected_at.tzinfo is None:
        detected_at = detected_at.replace(tzinfo=UTC)
    else:
        detected_at = detected_at.astimezone(UTC)
    device_name = " ".join(payload.device_name.split())
    try:
        detected_on = detected_at.astimezone(ZoneInfo("Europe/Madrid")).date()
    except ZoneInfoNotFoundError:
        detected_on = detected_at.date()
    event = db.scalar(
        select(PendingRebootEventModel).where(
            PendingRebootEventModel.company_id == payload.company_id,
            PendingRebootEventModel.device_name == device_name,
            PendingRebootEventModel.detected_on == detected_on,
        )
    )
    created = event is None
    if event is None:
        event = PendingRebootEventModel(
            company_id=payload.company_id,
            device_name=device_name,
            detected_on=detected_on,
            detected_at=detected_at,
            pending=payload.pending,
        )
        db.add(event)
    if created or detected_at >= _as_utc(event.detected_at):
        event.detected_at = detected_at
        event.pending = payload.pending
        event.observations = payload.observations.strip() or (
            "Urgente reiniciar" if payload.pending else "Sin reinicio pendiente"
        )
        event.source = payload.source.strip()
        event.received_at = datetime.now(UTC)
    db.commit()
    db.refresh(event)
    return event, created


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
