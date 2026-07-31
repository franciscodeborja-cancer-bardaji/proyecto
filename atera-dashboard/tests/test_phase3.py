import asyncio
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
import zipfile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.config import PROJECT_ROOT, Settings
from app.db import Base, get_db
from app.main import app
from app.models import (
    AlertModel,
    CompanyModel,
    DeviceDailySnapshotModel,
    DeviceModel,
    DevicePatchModel,
    MonthlyReportModel,
    PendingRebootEventModel,
    SyncRunModel,
)
from app.routes.exports import (
    export_alerts,
    export_companies_summary,
    export_grouped_alerts,
    export_sync_runs,
)
from app.schemas import DevicePatch, PendingRebootIn
from app.services.alert_grouping import group_alerts
from app.services.dashboard_data import get_dashboard_data as get_stored_dashboard_data
from app.services.mock_data import get_mock_dashboard_data
from app.services.monthly_report_docx import generate_monthly_report_docx
from app.services.monthly_reports import (
    MonthlyReportData,
    ReportClosedError,
    ReportSelection,
    build_monthly_report_data,
    close_monthly_report,
    default_report_selection,
    get_frozen_report_data,
    parse_manual_reboots,
    reopen_monthly_report,
    save_monthly_report,
)
from app.services.scoring import calculate_priority_score
from app.services.reboot_ingest import store_pending_reboot
from app.services.sync_service import SyncResult, make_alert_id, make_patch_id, sync_current_data
from app.services.sync_status import get_sync_status


class Phase3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_monthly_report_template_is_bundled_and_legacy_path_still_works(self) -> None:
        bundled_path = PROJECT_ROOT / "empresa.mes.202X.docx"

        default_settings = Settings(_env_file=None)
        legacy_settings = Settings(
            MONTHLY_REPORT_TEMPLATE="../empresa.mes.202X.docx",
            _env_file=None,
        )

        self.assertTrue(bundled_path.is_file())
        self.assertEqual(default_settings.monthly_report_template_path, bundled_path)
        self.assertEqual(legacy_settings.monthly_report_template_path, bundled_path)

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

    def test_machine_status_unknown_is_stored_but_hidden_from_dashboard(self) -> None:
        snapshot = get_mock_dashboard_data()
        snapshot.source = "atera"
        hidden_alert = snapshot.alerts[0]
        hidden_alert.title = "Machine Status Unknown"
        hidden_alert.alert_type = "Disponibilidad"
        hidden_alert.severity = "low"

        with self.Session() as db:
            with patch("app.services.sync_service.get_provider_data", return_value=snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            stored_count = db.scalar(select(func.count()).select_from(AlertModel))
            dashboard_data = get_stored_dashboard_data(db)

        self.assertEqual(stored_count, len(snapshot.alerts))
        self.assertIsNotNone(dashboard_data)
        self.assertEqual(len(dashboard_data.alerts), len(snapshot.alerts) - 1)
        self.assertNotIn("machine status unknown", {alert.title.casefold() for alert in dashboard_data.alerts})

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

    def test_real_sync_preserves_provider_resolution_time(self) -> None:
        snapshot = get_mock_dashboard_data()
        snapshot.source = "atera"
        resolved = snapshot.alerts[0]
        resolved.status = "resolved"
        resolved.resolved_at = "2026-07-11T10:25:30+00:00"
        expected = datetime(2026, 7, 11, 10, 25, 30)

        with self.Session() as db:
            with patch("app.services.sync_service.get_provider_data", return_value=snapshot):
                asyncio.run(sync_current_data(db, Settings(USE_MOCK_DATA=False)))
            stored = db.get(AlertModel, make_alert_id(resolved))

        self.assertIsNotNone(stored)
        self.assertEqual(stored.status, "resolved")
        self.assertEqual(stored.resolved_at_atera, expected)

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

    def test_manual_sync_route_redirects_after_success(self) -> None:
        result = SyncResult(
            customers_count=9,
            devices_count=178,
            alerts_count=3,
            source="atera",
            success=True,
        )
        with patch(
            "app.routes.dashboard.sync_current_data",
            new_callable=AsyncMock,
            return_value=result,
        ):
            with TestClient(app) as client:
                response = client.post("/sync", follow_redirects=False)

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/?sync=ok")

    def test_monthly_report_autofill_uses_period_data_and_hides_unknown_machine(self) -> None:
        observed_at = datetime(2026, 7, 12, 10, 0)
        company = CompanyModel(id="report-company", name="Empresa informe")
        device = DeviceModel(
            id="report-device",
            company_id=company.id,
            name="PC-INFORME",
            status="offline",
        )
        visible_alert = AlertModel(
            id="report-alert",
            company_id=company.id,
            company_name=company.name,
            device_id=device.id,
            device_name=device.name,
            alert_type="Rendimiento",
            title="CPU usage high",
            severity="high",
            status="resolved",
            created_at_atera=observed_at,
            first_seen_at=observed_at,
            last_seen_at=observed_at,
        )
        hidden_alert = AlertModel(
            id="hidden-report-alert",
            company_id=company.id,
            company_name=company.name,
            device_id=device.id,
            device_name=device.name,
            alert_type="Disponibilidad",
            title="Machine Status Unknown",
            severity="low",
            status="resolved",
            created_at_atera=observed_at,
            first_seen_at=observed_at,
            last_seen_at=observed_at,
        )
        repeated_alert = AlertModel(
            id="repeated-report-alert",
            company_id=company.id,
            company_name=company.name,
            device_id=device.id,
            device_name=device.name,
            alert_type="Rendimiento",
            title="CPU usage high",
            severity="high",
            status="resolved",
            created_at_atera=observed_at + timedelta(hours=2),
            first_seen_at=observed_at + timedelta(hours=2),
            last_seen_at=observed_at + timedelta(hours=2),
        )
        backfilled_prior_alert = AlertModel(
            id="prior-month-report-alert",
            company_id=company.id,
            company_name=company.name,
            device_id=device.id,
            device_name=device.name,
            alert_type="Rendimiento",
            title="Memory usage high",
            severity="high",
            status="resolved",
            created_at_atera=datetime(2026, 6, 30, 10, 0),
            first_seen_at=observed_at,
            last_seen_at=observed_at,
        )
        snapshot = DeviceDailySnapshotModel(
            company_id=company.id,
            device_id=device.id,
            device_name=device.name,
            snapshot_date=observed_at.date(),
            captured_at=observed_at,
            status="offline",
            last_seen=observed_at - timedelta(days=10),
            pending_patches=1,
            os="Microsoft Windows 10 Pro",
            os_version="22H2",
        )
        patch_item = DevicePatchModel(
            id="report-patch",
            company_id=company.id,
            device_id=device.id,
            device_name=device.name,
            name="Actualización de seguridad",
            kb_id="KB1234567",
            patch_class="Security Updates",
            provider_status="Available",
            is_active=True,
            first_seen_at=observed_at,
            last_seen_at=observed_at,
        )
        applied_candidate = DevicePatchModel(
            id="report-applied-patch",
            company_id=company.id,
            device_id=device.id,
            device_name=device.name,
            name="Actualización acumulativa",
            kb_id="KB7654321",
            patch_class="Security Updates",
            provider_status="Available",
            is_active=False,
            first_seen_at=observed_at - timedelta(days=2),
            last_seen_at=observed_at,
            no_longer_reported_at=observed_at + timedelta(days=1),
        )
        minor_driver = DevicePatchModel(
            id="report-minor-driver",
            company_id=company.id,
            device_id=device.id,
            device_name=device.name,
            name="Intel display driver",
            patch_class="Drivers",
            provider_status="Available",
            is_active=True,
            first_seen_at=observed_at,
            last_seen_at=observed_at,
        )
        with self.Session() as db:
            db.add_all(
                [
                    company,
                    device,
                    visible_alert,
                    repeated_alert,
                    backfilled_prior_alert,
                    hidden_alert,
                    snapshot,
                    patch_item,
                    applied_candidate,
                    minor_driver,
                ]
            )
            db.commit()
            data = build_monthly_report_data(db, company.id, 2026, 7)

        self.assertEqual(len(data.alerts), 1)
        self.assertEqual(data.alerts[0].occurrences, 2)
        self.assertEqual(data.alerts_by_severity["high"], 1)
        self.assertEqual(len(data.patches), 2)
        self.assertEqual([item.id for item in data.available_patches], ["report-patch"])
        self.assertEqual(
            [item.id for item in data.applied_patch_candidates],
            ["report-applied-patch"],
        )
        default_selection = default_report_selection(data)
        self.assertEqual(default_selection.patch_ids, {"report-patch"})
        self.assertEqual(default_selection.applied_patch_ids, set())
        with self.Session() as db:
            report = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Técnico",
                visits="",
                observations="",
                conclusions="",
                selection=ReportSelection(
                    patch_ids={"report-patch"},
                    applied_patch_ids={"report-applied-patch"},
                    applied_patch_dates={"report-applied-patch": "2026-07-13"},
                ),
            )
            frozen = close_monthly_report(
                db,
                report,
                company.name,
                data,
                ReportSelection(
                    patch_ids={"report-patch"},
                    applied_patch_ids={"report-applied-patch"},
                    applied_patch_dates={"report-applied-patch": "2026-07-13"},
                ),
            )
        self.assertEqual([item["id"] for item in frozen["available_patches"]], ["report-patch"])
        self.assertEqual(
            [item["id"] for item in frozen["applied_patches"]],
            ["report-applied-patch"],
        )
        self.assertEqual(len(data.offline_devices), 1)
        self.assertEqual(len(data.legacy_devices), 1)
        self.assertEqual(data.affected_devices, 1)

    def test_offline_devices_require_more_than_fifteen_days_without_activity(self) -> None:
        observed_at = datetime.now(UTC).replace(tzinfo=None)
        company = CompanyModel(id="offline-company", name="Empresa desconectados")
        old_device = DeviceModel(
            id="offline-old",
            company_id=company.id,
            name="PC-MAS-15-DIAS",
            status="offline",
        )
        recent_device = DeviceModel(
            id="offline-recent",
            company_id=company.id,
            name="PC-MENOS-15-DIAS",
            status="offline",
        )
        snapshots = [
            DeviceDailySnapshotModel(
                company_id=company.id,
                device_id=old_device.id,
                device_name=old_device.name,
                snapshot_date=observed_at.date(),
                captured_at=observed_at,
                status="offline",
                last_seen=observed_at - timedelta(days=16),
                pending_patches=0,
            ),
            DeviceDailySnapshotModel(
                company_id=company.id,
                device_id=recent_device.id,
                device_name=recent_device.name,
                snapshot_date=observed_at.date(),
                captured_at=observed_at,
                status="offline",
                last_seen=observed_at - timedelta(days=14),
                pending_patches=0,
            ),
        ]
        with self.Session() as db:
            db.add_all([company, old_device, recent_device, *snapshots])
            db.commit()
            data = build_monthly_report_data(
                db, company.id, observed_at.year, observed_at.month
            )

        self.assertEqual(
            [item.device_id for item in data.offline_devices],
            ["offline-old"],
        )

    def test_powershell_reboot_ingest_is_idempotent_and_populates_report(self) -> None:
        company = CompanyModel(id="reboot-company", name="Empresa reinicios")
        with self.Session() as db:
            db.add(company)
            db.commit()
            first, created = store_pending_reboot(
                db,
                PendingRebootIn(
                    company_id=company.id,
                    device_name="PC-REBOOT",
                    detected_at="2026-07-18T10:42:17+02:00",
                    pending=True,
                    observations="",
                ),
            )
            second, created_again = store_pending_reboot(
                db,
                PendingRebootIn(
                    company_id=company.id,
                    device_name="PC-REBOOT",
                    detected_at="2026-07-18T12:00:00+02:00",
                    pending=True,
                    observations="Confirmado por PowerShell",
                ),
            )
            first_id = first.id
            second_id = second.id
            data = build_monthly_report_data(db, company.id, 2026, 7)
            count = db.scalar(select(func.count()).select_from(PendingRebootEventModel))
            report = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Tecnico",
                visits="",
                observations="",
                conclusions="",
                selection=ReportSelection(),
            )
            frozen = close_monthly_report(
                db, report, company.name, data, ReportSelection()
            )

        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first_id, second_id)
        self.assertEqual(count, 1)
        self.assertEqual(len(data.external_reboots), 1)
        self.assertEqual(data.external_reboots[0]["device_name"], "PC-REBOOT")
        self.assertEqual(
            data.external_reboots[0]["observations"], "Confirmado por PowerShell"
        )
        self.assertEqual(frozen["reboot_devices"][0]["source"], "powershell")
        with self.Session() as db:
            store_pending_reboot(
                db,
                PendingRebootIn(
                    company_id="reboot-company",
                    device_name="PC-REBOOT",
                    detected_at="2026-07-19T09:00:00+02:00",
                    pending=False,
                    observations="Reinicio completado",
                ),
            )
            refreshed = build_monthly_report_data(db, "reboot-company", 2026, 7)
            count = db.scalar(select(func.count()).select_from(PendingRebootEventModel))
        self.assertEqual(count, 2)
        self.assertEqual(refreshed.external_reboots, [])

    def test_monthly_report_manual_fields_are_updated_without_duplicate(self) -> None:
        company = CompanyModel(id="draft-company", name="Empresa borrador")
        with self.Session() as db:
            db.add(company)
            db.commit()
            first = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Técnico",
                visits="Visita inicial",
                observations="Observación inicial",
                conclusions="Conclusión inicial",
            )
            first_id = first.id
            second = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Técnico",
                visits="Visita actualizada",
                observations="Observación actualizada",
                conclusions="Conclusión actualizada",
            )
            count = db.scalar(select(func.count()).select_from(MonthlyReportModel))

        self.assertEqual(second.id, first_id)
        self.assertEqual(count, 1)
        self.assertEqual(second.visits, "Visita actualizada")

    def test_manual_reboots_accept_copyable_rows_and_normalize_dates(self) -> None:
        rows = parse_manual_reboots(
            "PC-01 | 15/07/2026 | Pendiente | Avisado\n"
            "PC-02 | 2026-07-18 | Programado |"
        )

        self.assertEqual(rows[0]["reboot_date"], "2026-07-15")
        self.assertEqual(rows[0]["observations"], "Avisado")
        self.assertEqual(rows[1]["status"], "Programado")

    def test_manual_reboots_accept_literal_atera_column_copy(self) -> None:
        rows = parse_manual_reboots(
            "SRVERP\n\nSRVBACKUP\n\nSRVHV\n\nRAQUEL\n\n"
            "Jun 4, 2026 7:17:18 PM\n"
            "administrador (jun. 5, 2026 8:35:08 )\n"
            "En línea\nServidor\n0\n0\n0\n"
            "Microsoft Windows Server 2025 Standard x64\n5\n\n"
            "Jun 3, 2026 1:46:27 PM\n"
            "Administrador (jun. 3, 2026 5:29:09 )\n"
            "En línea\nServidor\n0\n0\n0\n"
            "Microsoft Windows Server 2025 Standard x64\n3\n\n"
            "Jun 4, 2026 9:50:35 PM\n"
            "Administrador (jun. 5, 2026 8:33:50 )\n"
            "En línea\nServidor\n0\n0\n0\n"
            "Microsoft Windows Server 2025 Standard x64\n3\n\n"
            "Jul 20, 2026 10:39:26 AM\n"
            "Raquel (jul. 20, 2026 10:41:52 )\n"
            "En línea\nPC\n0\n0\n0\nMicrosoft Windows 11 Pro x64"
        )

        self.assertEqual(
            [(row["device_name"], row["reboot_date"]) for row in rows],
            [
                ("SRVERP", "2026-06-04"),
                ("SRVBACKUP", "2026-06-03"),
                ("SRVHV", "2026-06-04"),
                ("RAQUEL", "2026-07-20"),
            ],
        )
        self.assertTrue(all(row["source"] == "atera" for row in rows))
        self.assertTrue(all(row["status"] == "Pendiente de reinicio" for row in rows))
        self.assertTrue(
            all(row["observations"] == "Último reinicio indicado por Atera" for row in rows)
        )

    def test_manual_reboots_accept_atera_row_by_row_copy_and_deduplicate(self) -> None:
        rows = parse_manual_reboots(
            "Nombre del agente\n"
            "PC-01\nJun 4, 2026 7:17:18 PM\nEn línea\nPC\n0\n"
            "PC-02\n5 jun. 2026 08:00:00\nEn línea\nPC\n0\n"
            "PC-01\n06/06/2026 09:00\nEn línea\nPC\n0"
        )

        self.assertEqual(
            [(row["device_name"], row["reboot_date"]) for row in rows],
            [("PC-01", "2026-06-04"), ("PC-02", "2026-06-05")],
        )

    def test_atera_reboot_rows_round_trip_through_normalized_text(self) -> None:
        imported = parse_manual_reboots("PC-01\nJun 4, 2026 7:17:18 PM\nEn línea\nPC")
        normalized = ReportSelection(manual_reboots=imported).manual_reboots_text
        reparsed = parse_manual_reboots(normalized)

        self.assertEqual(reparsed, imported)

    def test_atera_last_reboot_can_predate_report_month(self) -> None:
        company = CompanyModel(id="atera-reboot-company", name="Empresa Atera")
        selection = ReportSelection(
            manual_reboots=parse_manual_reboots(
                "SRVERP\nJun 4, 2026 7:17:18 PM\nEn línea\nServidor"
            )
        )
        data = MonthlyReportData(
            year=2026,
            month=7,
            period_label="Julio de 2026",
        )
        with self.Session() as db:
            db.add(company)
            db.commit()
            report = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Técnico",
                visits="",
                observations="",
                conclusions="",
                selection=selection,
            )
            close_monthly_report(db, report, company.name, data, selection)
            frozen = get_frozen_report_data(db, report)

        self.assertEqual(frozen["reboot_devices"][0]["reboot_date"], "2026-06-04")

    def test_large_report_form_can_be_saved_and_closed(self) -> None:
        route_tmp = tempfile.TemporaryDirectory()
        database_path = Path(route_tmp.name) / "large-report.db"
        route_engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(route_engine)
        route_session = sessionmaker(bind=route_engine)
        company_id = "large-report-company"
        with route_session() as db:
            db.add(CompanyModel(id=company_id, name="Empresa grande"))
            db.commit()

        def override_get_db():
            with route_session() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        try:
            payload = {
                f"applied_patch_date__candidate-{index}": ""
                for index in range(1_100)
            }
            payload["prepared_by"] = "Técnico"

            client = TestClient(app)
            try:
                payload["action"] = "save"
                saved = client.post(
                    "/reports/large-report-company/2026/7",
                    data=payload,
                    follow_redirects=False,
                )
                payload["action"] = "close"
                closed = client.post(
                    "/reports/large-report-company/2026/7",
                    data=payload,
                    follow_redirects=False,
                )
            finally:
                client.close()
        finally:
            app.dependency_overrides.pop(get_db, None)

        self.assertEqual(saved.status_code, 303)
        self.assertIn("saved=true", saved.headers["location"])
        self.assertEqual(closed.status_code, 303)
        self.assertIn("closed=true", closed.headers["location"])
        with route_session() as db:
            report = db.scalar(
                select(MonthlyReportModel).where(
                    MonthlyReportModel.company_id == company_id
                )
            )
        self.assertEqual(report.status, "closed")
        route_engine.dispose()
        route_tmp.cleanup()

    def test_closing_monthly_report_freezes_selection_and_blocks_edits(self) -> None:
        company = CompanyModel(id="closed-company", name="Empresa cerrada")
        alert = AlertModel(
            id="selected-alert",
            company_id=company.id,
            company_name=company.name,
            device_name="PC-01",
            alert_type="Rendimiento",
            title="CPU elevada",
            severity="high",
            status="resolved",
            first_seen_at=datetime(2026, 7, 10, 10, 0),
            last_seen_at=datetime(2026, 7, 10, 10, 0),
        )
        data = MonthlyReportData(
            year=2026,
            month=7,
            period_label="Julio de 2026",
            alerts=[alert],
            total_devices=1,
            snapshot_days=1,
            expected_snapshot_days=23,
        )
        selection = ReportSelection(
            alert_ids={alert.id},
            manual_reboots=[
                {
                    "device_name": "PC-01",
                    "reboot_date": "2026-07-17",
                    "status": "Pendiente",
                    "observations": "Confirmado por el tecnico",
                }
            ],
        )
        with self.Session() as db:
            db.add(company)
            db.commit()
            report = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Técnico",
                visits="Visita",
                observations="Observación",
                conclusions="Conclusión",
                selection=selection,
            )
            close_monthly_report(db, report, company.name, data, selection)
            frozen = get_frozen_report_data(db, report)
            with self.assertRaises(ReportClosedError):
                save_monthly_report(
                    db,
                    company.id,
                    2026,
                    7,
                    prepared_by="Otro",
                    visits="Cambio",
                    observations="Cambio",
                    conclusions="Cambio",
                    selection=ReportSelection(),
                )

        self.assertEqual(report.status, "closed")
        self.assertEqual([item["id"] for item in frozen["alerts"]], [alert.id])
        self.assertEqual(frozen["pending_reboots"], 1)
        self.assertEqual(frozen["reboot_devices"][0]["reboot_date"], "2026-07-17")
        self.assertEqual(frozen["conclusions"], "Conclusión")

    def test_closed_monthly_report_can_be_reopened_for_a_new_version(self) -> None:
        company = CompanyModel(id="reopen-company", name="Empresa reabierta")
        data = MonthlyReportData(year=2026, month=7, period_label="Julio de 2026")
        with self.Session() as db:
            db.add(company)
            db.commit()
            report = save_monthly_report(
                db,
                company.id,
                2026,
                7,
                prepared_by="Técnico",
                visits="",
                observations="",
                conclusions="",
                selection=ReportSelection(),
            )
            close_monthly_report(db, report, company.name, data, ReportSelection())
            reopen_monthly_report(db, report)
            frozen = get_frozen_report_data(db, report)

        self.assertEqual(report.status, "draft")
        self.assertIsNone(frozen)

    def test_word_report_uses_template_and_frozen_content(self) -> None:
        template_path = PROJECT_ROOT / "empresa.mes.202X.docx"
        frozen = {
            "company_id": "word-company",
            "company_name": "Empresa Word",
            "year": 2026,
            "month": 7,
            "period_label": "Julio de 2026",
            "closed_at": "2026-07-23T15:30:00+00:00",
            "prepared_by": "Técnico",
            "visits": "Visita registrada",
            "observations": "Observación registrada",
            "conclusions": "Conclusión registrada",
            "alerts": [
                {
                    "device_name": "PC-01",
                    "title": "CPU elevada",
                    "problem": "CPU 100.00%",
                    "status": "resolved",
                    "report_status": "false_positive",
                    "alert_type": "Rendimiento",
                    "severity": "high",
                    "created_at": "2026-07-20T08:00:00+00:00",
                    "resolved_at": "2026-07-20T10:00:00+00:00",
                    "occurrences": 3,
                }
            ],
            "offline_devices": [
                {
                    "device_name": "PC-OFFLINE",
                    "status": "offline",
                    "last_seen": "2026-07-19T08:00:00+00:00",
                }
            ],
            "patches": [
                {
                    "device_name": "PC-01",
                    "kb_id": "KB100",
                    "name": "Actualización disponible",
                    "provider_status": "Available",
                    "report_status": "available",
                },
                {
                    "device_name": "PC-02",
                    "kb_id": "KB200",
                    "name": "Actualización aplicada",
                    "provider_status": "Available",
                    "report_status": "applied",
                    "applied_at": "2026-07-18",
                },
            ],
            "available_patches": [{"id": "available"}],
            "applied_patches": [{"id": "applied"}],
            "reboot_devices": [
                {
                    "device_name": "PC-REBOOT",
                    "reboot_date": "2026-07-17",
                    "status": "Programado",
                    "observations": "Avisado al usuario",
                    "source": "manual",
                }
            ],
            "pending_reboots": 1,
            "legacy_devices": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            output = generate_monthly_report_docx(frozen, template_path, Path(directory))
            document = Document(output)
            with zipfile.ZipFile(output) as package:
                document_xml = package.read("word/document.xml").decode("utf-8")

        self.assertTrue(output.name.endswith(".07.2026.docx"))
        self.assertEqual(len(document.sections), 2)
        self.assertTrue(document.settings.odd_and_even_pages_header_footer)
        header_references = document.sections[-1]._sectPr.findall(qn("w:headerReference"))
        self.assertEqual(
            {reference.get(qn("w:type")) for reference in header_references},
            {"default", "even", "first"},
        )
        self.assertEqual(len({reference.get(qn("r:id")) for reference in header_references}), 1)
        self.assertIn("Empresa Word", document_xml)
        self.assertIn("Observaciones y conclusiones", document_xml)
        self.assertNotIn("Revisión de Antivirus", document_xml)
        self.assertEqual(len(document.tables), 4)
        self.assertEqual(document.tables[0].rows[0].cells[3].text, "FECHA Y HORA")
        self.assertEqual(document.tables[0].rows[1].cells[0].text, "PC-01")
        self.assertEqual(document.tables[0].rows[1].cells[2].text, "Falso positivo")
        self.assertEqual(document.tables[1].rows[0].cells[2].text, "ÚLTIMA CONEXIÓN")
        self.assertEqual(document.tables[1].rows[1].cells[0].text, "PC-OFFLINE")
        self.assertEqual(document.tables[2].rows[1].cells[0].text, "PC-REBOOT")
        self.assertEqual(document.tables[2].rows[1].cells[1].text, "17/07/2026")
        self.assertEqual(document.tables[2].rows[1].cells[2].text, "Programado")
        self.assertEqual(document.tables[3].rows[1].cells[2].text, "DISPONIBLE")
        self.assertEqual(document.tables[3].rows[2].cells[2].text, "ACTUALIZADO (18/07/2026)")
        self.assertTrue(any(p.text == "Fecha del informe: 23/07/2026" for p in document.paragraphs))
        signature = next(p for p in document.paragraphs if p.text == "Técnico · Técnico responsable")
        self.assertEqual(signature.alignment, WD_ALIGN_PARAGRAPH.RIGHT)
        self.assertEqual(signature.paragraph_format.space_before.pt, 36)
        visits_heading = next(
            p
            for p in document.paragraphs
            if p.text == "Visitas realizadas a las instalaciones del cliente"
        )
        self.assertEqual(visits_heading.paragraph_format.space_before.pt, 24)
        self.assertFalse(
            any(not p.text.strip() and p.style.name == "Ciberseguridad" for p in document.paragraphs)
        )


if __name__ == "__main__":
    unittest.main()
