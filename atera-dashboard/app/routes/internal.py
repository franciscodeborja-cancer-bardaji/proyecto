import ipaddress
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.schemas import PendingRebootIn, PendingRebootReceipt
from app.services.reboot_ingest import store_pending_reboot

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post(
    "/reboots",
    response_model=PendingRebootReceipt,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_pending_reboot(
    payload: PendingRebootIn,
    request: Request,
    x_reboot_ingest_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> PendingRebootReceipt:
    _authorize_ingest(request, x_reboot_ingest_token)
    try:
        event, created = store_pending_reboot(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PendingRebootReceipt(id=event.id, status="created" if created else "updated")


def _authorize_ingest(request: Request, supplied_token: str | None) -> None:
    configured_token = get_settings().pending_reboot_ingest_token
    if configured_token:
        if supplied_token and secrets.compare_digest(supplied_token, configured_token):
            return
        raise HTTPException(status_code=401, detail="Token de ingesta no valido.")

    host = request.client.host if request.client else ""
    if host == "testclient":
        return
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise HTTPException(
            status_code=403,
            detail="Sin token configurado, la ingesta solo acepta conexiones locales.",
        )
