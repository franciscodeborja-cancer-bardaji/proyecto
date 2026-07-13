from sqlalchemy.orm import Session

from app.config import Settings
from app.schemas import DashboardData
from app.services.dashboard_data import get_dashboard_data as get_stored_dashboard_data
from app.services.data_provider import get_dashboard_data as get_provider_dashboard_data


async def get_dashboard_or_provider(db: Session, settings: Settings) -> DashboardData:
    stored_data = get_stored_dashboard_data(db)
    return stored_data if stored_data is not None else await get_provider_dashboard_data(settings)
