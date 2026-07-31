import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db
from app.main import app
from app.models import CompanyModel, MonthlyReportContentModel, MonthlyReportModel
from app.services.monthly_reports import get_frozen_report_data


class HistoricalReportCompatibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_dir.name) / "compatibility.db"
        self.engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

        with self.Session() as db:
            company = CompanyModel(id="legacy-company", name="Empresa histórica")
            db.add(company)
            db.flush()
            report = MonthlyReportModel(
                company_id=company.id,
                report_year=2026,
                report_month=7,
                status="closed",
            )
            db.add(report)
            db.flush()
            db.add(
                MonthlyReportContentModel(
                    report_id=report.id,
                    frozen_data_json=json.dumps(
                        {
                            "company_id": company.id,
                            "company_name": company.name,
                            "year": 2026,
                            "month": 7,
                            "period_label": "Julio de 2026",
                            "alerts": [
                                {
                                    "id": "historical-alert",
                                    "device_name": "PC-HISTÓRICO",
                                    "title": "Alerta histórica",
                                    "severity": "medium",
                                    "status": "resolved",
                                    "created_at": "2026-07-10T08:00:00+00:00",
                                    "resolved_at": "2026-07-10T09:00:00+00:00",
                                }
                            ],
                            "patches": [],
                            "offline_devices": [],
                            "legacy_devices": [],
                            "reboot_devices": [],
                            "alerts_by_severity": {
                                "critical": 0,
                                "high": 0,
                                "medium": 1,
                                "low": 0,
                                "unknown": 0,
                            },
                            "total_devices": 1,
                            "affected_devices": 1,
                            "pending_reboots": 0,
                            "snapshot_days": 1,
                            "expected_snapshot_days": 1,
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            db.commit()
            self.report_id = report.id

        def override_get_db():
            with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db

    def tearDown(self) -> None:
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_historical_alert_fields_are_normalized_and_page_renders(self) -> None:
        with self.Session() as db:
            report = db.get(MonthlyReportModel, self.report_id)
            frozen = get_frozen_report_data(db, report)

        alert = frozen["alerts"][0]
        self.assertEqual(alert["occurrences"], 1)
        self.assertEqual(alert["problem"], "Alerta histórica")
        self.assertEqual(alert["member_ids"], ["historical-alert"])
        self.assertEqual(alert["report_status"], "problem")

        with TestClient(app) as client:
            response = client.get(
                "/reports?company_id=legacy-company&month=7&year=2026"
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Alerta histórica", response.text)

