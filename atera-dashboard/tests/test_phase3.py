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
from app.models import AlertModel, DeviceDailySnapshotModel, DevicePatchModel, SyncRunModel
from app.routes.exports import (
    export_alerts,
    export_companies_summary,
    export_grouped_alerts,
    export_sync_runs,
)
from app.schemas import DevicePatch
from app.services.alert_grouping import group_alerts
from app.services.mock_data import get_mock_dashboard_data
from app.services.scoring import calculate_priority_score
from app.services.sync_service import make_alert_id, make_patch_id, sync_current_data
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

    def test_real_sync_keeps_one_device_snapshot_per_day(self) -> None:
        snapshot = get_mock_dashboard_data()
        snapshot.source = "atera"
        device = snapshot.devices[0]
        device.last_seen = datetime.now(UTC).isoformat()
        device.last_reboot = (datetime.now(UTC) - timedelta(days=2)).isoformat()
        device.os_version = "22H2"
        device.os_build = "19045.0000"
        device.processor = "Test CPU"
        device.memory_mb = 16384

        with self.Session() as db:
            with patch("app.services.sync_service.get_provider_data", return_value=snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            first_count = db.scalar(select(func.count()).select_from(DeviceDailySnapshotModel))
            first_row = db.scalar(
                select(DeviceDailySnapshotModel).where(
                    DeviceDailySnapshotModel.device_id == device.id
                )
            )
            first_captured_at = first_row.captured_at

            device.pending_patches += 1
            with patch("app.services.sync_service.get_provider_data", return_value=snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            second_count = db.scalar(select(func.count()).select_from(DeviceDailySnapshotModel))
            second_row = db.scalar(
                select(DeviceDailySnapshotModel).where(
                    DeviceDailySnapshotModel.device_id == device.id
                )
            )

        self.assertEqual(first_count, len(snapshot.devices))
        self.assertEqual(second_count, first_count)
        self.assertGreaterEqual(second_row.captured_at, first_captured_at)
        self.assertEqual(second_row.pending_patches, device.pending_patches)
        self.assertEqual(second_row.processor, "Test CPU")
        self.assertEqual(second_row.memory_mb, 16384)

    def test_patch_lifecycle_waits_for_complete_device_fetch_and_can_reopen(self) -> None:
        first_snapshot = get_mock_dashboard_data()
        first_snapshot.source = "atera"
        device = first_snapshot.devices[0]
        patch_item = DevicePatch(
            company_id=device.company_id,
            device_id=device.id,
            device_name=device.name,
            name="Actualización de seguridad de prueba (KB1234567)",
            kb_id="KB1234567",
            patch_class="Security Updates",
            provider_status="Available",
            raw={"kbId": "KB1234567", "status": "Available"},
        )
        patch_id = make_patch_id(patch_item)
        first_snapshot.patches = [patch_item, patch_item.model_copy(deep=True)]
        first_snapshot.patches_synced_device_ids = [device.id]

        incomplete_snapshot = first_snapshot.model_copy(deep=True)
        incomplete_snapshot.patches = []
        incomplete_snapshot.patches_synced_device_ids = []

        complete_empty_snapshot = incomplete_snapshot.model_copy(deep=True)
        complete_empty_snapshot.patches_synced_device_ids = [device.id]

        with self.Session() as db:
            with patch("app.services.sync_service.get_provider_data", return_value=first_snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            first_count = db.scalar(select(func.count()).select_from(DevicePatchModel))

            with patch("app.services.sync_service.get_provider_data", return_value=incomplete_snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            after_incomplete = db.get(DevicePatchModel, patch_id)
            self.assertTrue(after_incomplete.is_active)

            with patch("app.services.sync_service.get_provider_data", return_value=complete_empty_snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            after_disappearance = db.get(DevicePatchModel, patch_id)
            self.assertFalse(after_disappearance.is_active)
            self.assertIsNotNone(after_disappearance.no_longer_reported_at)

            with patch("app.services.sync_service.get_provider_data", return_value=first_snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            reopened = db.get(DevicePatchModel, patch_id)
            final_count = db.scalar(select(func.count()).select_from(DevicePatchModel))

        self.assertEqual(first_count, 1)
        self.assertEqual(final_count, first_count)
        self.assertTrue(reopened.is_active)
        self.assertIsNone(reopened.no_longer_reported_at)
        self.assertEqual(reopened.provider_status, "Available")

    def test_real_sync_resolves_missing_alert_and_reopens_it_if_it_returns(self) -> None:
        first_snapshot = get_mock_dashboard_data()
        first_snapshot.source = "atera"
        tracked_alert = next(alert for alert in first_snapshot.alerts if alert.status == "open")
        tracked_alert_id = make_alert_id(tracked_alert)

        second_snapshot = first_snapshot.model_copy(deep=True)
        second_snapshot.alerts = [
            alert for alert in second_snapshot.alerts if make_alert_id(alert) != tracked_alert_id
        ]

        with self.Session() as db:
            with patch("app.services.sync_service.get_provider_data", return_value=first_snapshot):
                first = asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            count_after_first = db.scalar(select(func.count()).select_from(AlertModel))

            with patch("app.services.sync_service.get_provider_data", return_value=second_snapshot):
                second = asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            missing = db.get(AlertModel, tracked_alert_id)
            count_after_second = db.scalar(select(func.count()).select_from(AlertModel))

            self.assertTrue(first.success)
            self.assertTrue(second.success)
            self.assertEqual(count_after_second, count_after_first)
            self.assertIsNotNone(missing)
            self.assertEqual(missing.status, "resolved")
            self.assertIsNotNone(missing.resolved_at_atera)

            with patch("app.services.sync_service.get_provider_data", return_value=first_snapshot):
                third = asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            reopened = db.get(AlertModel, tracked_alert_id)

        self.assertTrue(third.success)
        self.assertIsNotNone(reopened)
        self.assertEqual(reopened.status, "open")
        self.assertIsNone(reopened.resolved_at_atera)

    def test_mock_snapshot_does_not_resolve_missing_real_alerts(self) -> None:
        real_snapshot = get_mock_dashboard_data()
        real_snapshot.source = "atera"
        tracked_alert = next(alert for alert in real_snapshot.alerts if alert.status == "open")
        tracked_alert_id = make_alert_id(tracked_alert)
        mock_snapshot = real_snapshot.model_copy(deep=True)
        mock_snapshot.source = "mock"
        mock_snapshot.alerts = [
            alert for alert in mock_snapshot.alerts if make_alert_id(alert) != tracked_alert_id
        ]

        with self.Session() as db:
            with patch("app.services.sync_service.get_provider_data", return_value=real_snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            with patch("app.services.sync_service.get_provider_data", return_value=mock_snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=True)))
            stored = db.get(AlertModel, tracked_alert_id)

        self.assertIsNotNone(stored)
        self.assertEqual(stored.status, "open")
        self.assertIsNone(stored.resolved_at_atera)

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
