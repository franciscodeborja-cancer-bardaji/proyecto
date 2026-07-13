from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ReviewStateModel


REVIEW_STATUSES = (
    "nueva",
    "revisada",
    "falso_positivo",
    "resuelta",
    "pendiente_cliente",
    "pendiente_reinicio",
    "pendiente_actualizacion",
    "requiere_intervencion",
    "ignorada",
)


def get_review_state_map(db: Session, company_id: str | None = None) -> dict[str, ReviewStateModel]:
    statement = select(ReviewStateModel).where(ReviewStateModel.grouped_key.is_not(None))
    if company_id:
        statement = statement.where(ReviewStateModel.company_id == company_id)
    return {
        state.grouped_key: state
        for state in db.scalars(statement).all()
        if state.grouped_key is not None
    }


def save_group_review(
    db: Session,
    *,
    grouped_key: str,
    company_id: str,
    device_name: str,
    alert_type: str,
    review_status: str,
    technician: str | None,
    internal_note: str | None,
    client_note: str | None,
) -> ReviewStateModel:
    state = db.scalar(select(ReviewStateModel).where(ReviewStateModel.grouped_key == grouped_key))
    if state is None:
        state = ReviewStateModel(grouped_key=grouped_key, company_id=company_id)
        db.add(state)
    state.company_id = company_id
    state.device_name = device_name
    state.alert_type = alert_type
    state.review_status = review_status
    state.technician = technician.strip() or None if technician else None
    state.internal_note = internal_note.strip() or None if internal_note else None
    state.client_note = client_note.strip() or None if client_note else None
    state.reviewed_at = datetime.now(UTC)
    db.commit()
    db.refresh(state)
    return state
