import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.config import Settings
from app.db import Base
from app.main import app
from app.models import AlertModel, SyncRunModel
from app.routes.exports import (
    export_alerts,
    export_companies_summary,
    export_grouped_alerts,
    export_sync_runs,
)
from app.services.alert_grouping import group_alerts
from app.services.mock_data import get_mock_dashboard_data
from app.services.scoring import calculate_priority_score
from app.services.sync_service import make_alert_id, sync_current_data
from app.services.sync_status import get_sync_status


class Phase3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_alert_id_is_deterministic(self) -> None:
        alert = get_mock_dashboard_data().alerts[0]
        self.assertEqual(make_alert_id(alert), make_alert_id(alert))

    def test_grouping_is_consistent(self) -> None:
        data = get_mock_dashboard_data()
        first = group_alerts(data.alerts)
        second = group_alerts(list(reversed(data.alerts)))
        self.assertEqual(
            {(group.company_id, group.device_name, group.alert_type, group.count) for group in first},
            {(group.company_id, group.device_name, group.alert_type, group.count) for group in second},
        )

    def test_scoring_accepts_zeroes(self) -> None:
        self.assertEqual(calculate_priority_score(0, 0, 0, 0, 0, 0, False), 0)

    def test_mock_sync_does_not_duplicate_alerts(self) -> None:
        settings = Settings(USE_MOCK_DATA=True)
        with self.Session() as db:
            first = asyncio.run(sync_current_data(db, settings))
            first_count = db.scalar(select(func.count()).select_from(AlertModel))
            second = asyncio.run(sync_current_data(db, settings))
            second_count = db.scalar(select(func.count()).select_from(AlertModel))
        self.assertTrue(first.success)
        self.assertTrue(second.success)
        self.assertEqual(first_count, first.alerts_count)
        self.assertEqual(second_count, first_count)

    def test_atera_fallback_preserves_last_real_snapshot(self) -> None:
        fallback_data = get_mock_dashboard_data()
        fallback_data.source = "atera_fallback"
        fallback_data.warning = "Atera no disponible"
        with self.Session() as db:
            asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=True)))
            alerts_before = db.scalar(select(func.count()).select_from(AlertModel))
            with patch("app.services.sync_service.get_provider_data", return_value=fallback_data):
                result = asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            alerts_after = db.scalar(select(func.count()).select_from(AlertModel))
            latest_run = db.scalars(select(SyncRunModel).order_by(SyncRunModel.id.desc())).first()
        self.assertFalse(result.success)
        self.assertEqual(alerts_after, alerts_before)
        self.assertIsNotNone(latest_run)
        self.assertFalse(latest_run.success)
        self.assertEqual(latest_run.source, "atera_fallback")

    def test_sync_status_marks_old_success_as_stale(self) -> None:
        old_success = SyncRunModel(
            source="atera",
            started_at=datetime.now(UTC) - timedelta(hours=4),
            finished_at=datetime.now(UTC) - timedelta(hours=4),
            success=True,
        )
        with self.Session() as db:
            db.add(old_success)
            db.commit()
            status = get_sync_status(db, stale_after_minutes=180)
        self.assertEqual(status.last_success, old_success)
        self.assertTrue(status.is_stale)

    def test_csv_exports_have_expected_headers(self) -> None:
        settings = Settings(USE_MOCK_DATA=True)
        with self.Session() as db:
            asyncio.run(sync_current_data(db, settings))
            responses = {
                "alerts": asyncio.run(export_alerts(db=db)),
                "grouped": asyncio.run(export_grouped_alerts(db=db)),
                "companies": asyncio.run(export_companies_summary(db=db)),
                "sync_runs": asyncio.run(export_sync_runs(db=db)),
            }
        headers = {
            name: response.body.decode("utf-8-sig").splitlines()[0]
            for name, response in responses.items()
        }
        self.assertEqual(
            headers["alerts"],
            "company_name,device_name,alert_type,title,severity,status,created_at_atera,last_seen_at",
        )
        self.assertEqual(
            headers["grouped"],
            "company_name,device_name,alert_type,severity_max,count,first_seen,last_seen,status",
        )
        self.assertIn("pending_reboots", headers["companies"])
        self.assertIn("error_message", headers["sync_runs"])

    def test_ticket_review_routes_are_not_registered(self) -> None:
        paths = {route.path for route in app.routes if hasattr(route, "path")}
        self.assertNotIn("/review", paths)
        self.assertNotIn("/companies/{company_id}/groups/{grouped_key}/review", paths)

    def test_dashboard_renders_successfully(self) -> None:
        with TestClient(app) as client:
            response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Estado de sincronizacion", response.text)


if __name__ == "__main__":
    unittest.main()
