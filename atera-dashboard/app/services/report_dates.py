"""Formateo centralizado de fechas para informes auditables."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def format_report_datetime(value: str | datetime | None, *, round_minutes: int | None = None) -> str:
    parsed = parse_report_datetime(value)
    if parsed is None:
        return "N/D" if not value else str(value)
    if round_minutes:
        parsed = round_datetime(parsed, round_minutes)
    return parsed.strftime("%d/%m/%Y %H:%M")


def format_report_date(value: str | datetime | None) -> str:
    parsed = parse_report_datetime(value)
    if parsed is None:
        return "N/D" if not value else str(value)
    return parsed.strftime("%d/%m/%Y")


def format_report_range(start_value: str | datetime | None, end_value: str | datetime | None) -> str:
    start = parse_report_datetime(start_value)
    if start is None:
        return "N/D"
    end = parse_report_datetime(end_value)
    if end is None:
        return start.strftime("%d/%m/%Y %H:%M")
    if end.date() == start.date():
        return f"{start:%d/%m/%Y %H:%M} a {end:%H:%M}"
    return f"{start:%d/%m/%Y %H:%M} a {end:%d/%m/%Y %H:%M}"


def round_datetime(value: datetime, minutes: int = 30) -> datetime:
    """Redondea a intervalos configurables cuando el minuto exacto no aporta valor."""
    if minutes <= 0 or 60 % minutes:
        raise ValueError("El intervalo debe ser un divisor positivo de 60 minutos.")
    seconds = minutes * 60
    rounded = ((value.minute * 60 + value.second + seconds / 2) // seconds) * seconds
    return value.replace(minute=0, second=0, microsecond=0) + timedelta(seconds=rounded)


def parse_report_datetime(value: str | datetime | None) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        candidate = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            for pattern in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
                try:
                    parsed = datetime.strptime(candidate, pattern)
                    break
                except ValueError:
                    pass
            else:
                return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    try:
        madrid = ZoneInfo("Europe/Madrid")
    except ZoneInfoNotFoundError:
        madrid = timezone(timedelta(hours=2 if 4 <= parsed.month <= 10 else 1))
    return parsed.astimezone(madrid)
