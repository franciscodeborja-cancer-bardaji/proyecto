from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SyncRunModel


@dataclass(frozen=True)
class SyncStatus:
    latest_run: SyncRunModel | None
    last_success: SyncRunModel | None
    last_failure: SyncRunModel | None
    is_stale: bool


def get_sync_status(db: Session, stale_after_minutes: int) -> SyncStatus:
    runs = list(db.scalars(select(SyncRunModel).order_by(SyncRunModel.id.desc())).all())
    latest_run = runs[0] if runs else None
    last_success = next((run for run in runs if run.success), None)
    last_failure = next((run for run in runs if not run.success), None)
    is_stale = _is_stale(last_success, stale_after_minutes)
    return SyncStatus(
        latest_run=latest_run,
        last_success=last_success,
        last_failure=last_failure,
        is_stale=is_stale,
    )


def _is_stale(run: SyncRunModel | None, stale_after_minutes: int) -> bool:
    if run is None or run.finished_at is None:
        return True
    completed_at = run.finished_at
    if completed_at.tzinfo is None:
        completed_at = completed_at.replace(tzinfo=UTC)
    age_seconds = (datetime.now(UTC) - completed_at).total_seconds()
    return age_seconds > stale_after_minutes * 60
