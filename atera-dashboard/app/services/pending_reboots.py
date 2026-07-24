"""Ingesta del resultado de un futuro script PowerShell de reinicios."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path


def load_pending_reboots(
    path: Path | str | None,
    *,
    company_id: str,
    company_name: str,
    year: int,
    month: int,
) -> list[dict[str, str]]:
    """Lee JSON/CSV y devuelve filas compatibles con el formulario mensual.

    La ausencia del archivo no es un error: hasta que exista el script externo,
    Atera seguira mostrando el dato como no disponible.
    """
    if not path:
        return []
    source = Path(path)
    if not source.exists():
        return []
    rows = _read_rows(source)
    imported: list[dict[str, str]] = []
    for row in rows:
        if not _belongs_to_company(row, company_id, company_name):
            continue
        if not _is_pending(row):
            continue
        device_name = _first(row, "device_name", "equipo", "computer_name", "hostname")
        observed_at = _first(row, "reboot_date", "fecha", "detected_at", "detectedAt")
        if not device_name or not observed_at:
            continue
        parsed = _parse_date(observed_at)
        if parsed is None or parsed.year != year or parsed.month != month:
            continue
        imported.append(
            {
                "device_name": device_name,
                "reboot_date": parsed.date().isoformat(),
                "status": _first(row, "status", "estado") or "Pendiente de reinicio",
                "observations": _first(row, "observations", "observaciones")
                or "Urgente reiniciar",
            }
        )
    return _deduplicate(imported)


def _read_rows(path: Path) -> list[dict]:
    if path.suffix.casefold() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    if path.suffix.casefold() != ".json":
        raise ValueError("El archivo de reinicios debe ser JSON o CSV.")
    with path.open("r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict):
        payload = payload.get("reinicios") or payload.get("pending_reboots") or []
    if not isinstance(payload, list):
        raise ValueError("El JSON de reinicios debe contener una lista de registros.")
    return [row for row in payload if isinstance(row, dict)]


def _belongs_to_company(row: dict, company_id: str, company_name: str) -> bool:
    row_id = _first(row, "company_id", "empresa_id", "customer_id")
    row_name = _first(row, "company_name", "empresa", "customer_name")
    if row_id:
        return row_id.casefold() == company_id.casefold()
    if row_name:
        return row_name.casefold() == company_name.casefold()
    return False  # Evita asignar un reinicio a la empresa equivocada.


def _is_pending(row: dict) -> bool:
    value = _first(row, "pending", "pending_reboot", "pending_file_rename_operations")
    return not value or value.casefold() not in {"0", "false", "no", "none"}


def _parse_date(value: str) -> datetime | None:
    candidate = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        for pattern in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
            try:
                return datetime.strptime(candidate, pattern)
            except ValueError:
                pass
    return None


def _first(row: dict, *keys: str) -> str:
    lowered = {str(key).casefold(): value for key, value in row.items()}
    for key in keys:
        value = lowered.get(key.casefold())
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _deduplicate(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    unique: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        unique[(row["device_name"].casefold(), row["reboot_date"])] = row
    return sorted(unique.values(), key=lambda row: (row["reboot_date"], row["device_name"].casefold()))
