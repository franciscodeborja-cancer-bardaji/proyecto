import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.db import init_db
from app.routes import companies, dashboard, exports, review

BASE_DIR = Path(__file__).resolve().parent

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


def review_label(value: str) -> str:
    labels = {
        "nueva": "Nueva",
        "revisada": "Revisada",
        "falso_positivo": "Falso positivo",
        "resuelta": "Resuelta",
        "pendiente_cliente": "Pendiente cliente",
        "pendiente_reinicio": "Pendiente reinicio",
        "pendiente_actualizacion": "Pendiente actualizacion",
        "requiere_intervencion": "Requiere intervencion",
        "ignorada": "Ignorada",
    }
    return labels.get(value, value)


def format_datetime(value: str | None) -> str:
    if not value:
        return "N/D"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone().strftime("%d/%m/%Y %H:%M")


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
app.state.templates.env.filters["review_label"] = review_label
app.state.templates.env.filters["format_datetime"] = format_datetime
app.state.templates.env.filters["time_ago"] = time_ago

app.include_router(dashboard.router)
app.include_router(companies.router)
app.include_router(review.router)
app.include_router(exports.router)
