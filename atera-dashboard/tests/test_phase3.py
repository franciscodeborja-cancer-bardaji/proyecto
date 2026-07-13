import asyncio
import unittest

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.config import Settings
from app.db import Base
from app.models import AlertModel
from app.routes.exports import export_grouped_alerts
from app.services.alert_grouping import group_alerts, make_grouped_key
from app.services.mock_data import get_mock_dashboard_data
from app.services.review_service import get_review_state_map, save_group_review
from app.services.scoring import calculate_priority_score
from app.services.sync_service import make_alert_id, sync_current_data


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

    def test_grouped_key_is_stable(self) -> None:
        data = get_mock_dashboard_data()
        first = group_alerts(data.alerts)
        second = group_alerts(list(reversed(data.alerts)))
        self.assertEqual(
            {group.grouped_key for group in first}, {group.grouped_key for group in second}
        )
        group = first[0]
        self.assertEqual(
            group.grouped_key,
            make_grouped_key(group.company_id, group.device_name, group.alert_type),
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

    def test_grouped_alert_export_has_expected_headers(self) -> None:
        settings = Settings(USE_MOCK_DATA=True)
        with self.Session() as db:
            asyncio.run(sync_current_data(db, settings))
            response = asyncio.run(export_grouped_alerts(db=db))
        header = response.body.decode("utf-8-sig").splitlines()[0]
        self.assertEqual(
            header,
            "company_name,device_name,alert_type,severity_max,count,first_seen,last_seen,review_status,internal_note,client_note",
        )

    def test_group_review_is_saved_and_reused(self) -> None:
        data = get_mock_dashboard_data()
        group = group_alerts(data.alerts)[0]
        with self.Session() as db:
            save_group_review(
                db,
                grouped_key=group.grouped_key,
                company_id=group.company_id,
                device_name=group.device_name,
                alert_type=group.alert_type,
                review_status="revisada",
                technician="Tecnico",
                internal_note="Nota interna",
                client_note="Nota cliente",
            )
            reviewed = group_alerts(data.alerts, get_review_state_map(db))
        saved_group = next(item for item in reviewed if item.grouped_key == group.grouped_key)
        self.assertEqual(saved_group.review_status, "revisada")
        self.assertEqual(saved_group.internal_note, "Nota interna")


if __name__ == "__main__":
    unittest.main()
