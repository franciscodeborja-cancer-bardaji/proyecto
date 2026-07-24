import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.db import init_db
from app.routes import companies, dashboard, exports, internal, reports

BASE_DIR = Path(__file__).resolve().parent
try:
    MADRID_TZ = ZoneInfo("Europe/Madrid")
except ZoneInfoNotFoundError:
    MADRID_TZ = None

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Atera Dashboard MVP", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.state.templates = Jinja2Templates(directory=BASE_DIR / "templates")


def severity_label(value: str) -> str:
    labels = {
        "critical": "Crítica",
        "high": "Aviso",
        "medium": "Aviso",
        "low": "Informativa",
        "unknown": "Sin clasificar",
    }
    return labels.get(value, value)


def status_label(value: str) -> str:
    labels = {
        "open": "Abierta",
        "resolved": "Resuelta",
        "unknown": "Sin clasificar",
    }
    return labels.get(value, value)


def format_datetime(value: str | datetime | None) -> str:
    if not value:
        return "N/D"
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return _format_madrid_datetime(parsed)


def _format_madrid_datetime(value: datetime) -> str:
    value_utc = value.astimezone(UTC)
    if MADRID_TZ is not None:
        return value_utc.astimezone(MADRID_TZ).strftime("%d/%m/%Y %H:%M %Z")

    offset_hours = 2 if _is_madrid_summer_time(value_utc) else 1
    zone = timezone(timedelta(hours=offset_hours), name="CEST" if offset_hours == 2 else "CET")
    return value_utc.astimezone(zone).strftime("%d/%m/%Y %H:%M %Z")


def _is_madrid_summer_time(value_utc: datetime) -> bool:
    year = value_utc.year
    dst_start = _last_sunday(year, 3).replace(hour=1, minute=0, second=0, microsecond=0, tzinfo=UTC)
    dst_end = _last_sunday(year, 10).replace(hour=1, minute=0, second=0, microsecond=0, tzinfo=UTC)
    return dst_start <= value_utc < dst_end


def _last_sunday(year: int, month: int) -> datetime:
    day = 31
    while True:
        candidate = datetime(year, month, day)
        if candidate.weekday() == 6:
            return candidate
        day -= 1


def time_ago(value: str | None) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    minutes = max(0, int((datetime.now(UTC) - parsed.astimezone(UTC)).total_seconds() / 60))
    if minutes <= 100:
        return f"Hace {minutes} min"
    days, remainder = divmod(minutes, 24 * 60)
    hours, mins = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days} d")
    if hours:
        parts.append(f"{hours} h")
    if mins or not parts:
        parts.append(f"{mins} min")
    return "Hace " + " ".join(parts)


app.state.templates.env.filters["severity_label"] = severity_label
app.state.templates.env.filters["status_label"] = status_label
app.state.templates.env.filters["format_datetime"] = format_datetime
app.state.templates.env.filters["time_ago"] = time_ago

app.include_router(dashboard.router)
app.include_router(companies.router)
app.include_router(exports.router)
app.include_router(reports.router)
app.include_router(internal.router)
