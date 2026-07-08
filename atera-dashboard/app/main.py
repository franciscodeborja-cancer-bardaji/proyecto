import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.routes import companies, dashboard

BASE_DIR = Path(__file__).resolve().parent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)

app = FastAPI(title="Atera Dashboard MVP")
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


app.state.templates.env.filters["severity_label"] = severity_label

app.include_router(dashboard.router)
app.include_router(companies.router)
