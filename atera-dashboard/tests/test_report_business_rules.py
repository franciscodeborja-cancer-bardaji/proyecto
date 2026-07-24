import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from app.services.pending_reboots import load_pending_reboots
from app.services.report_business_rules import (
    classify_incident_problem,
    infer_patch_report_status,
    patch_sort_key,
    should_include_patch,
)
from app.services.report_dates import (
    format_report_datetime,
    format_report_range,
    round_datetime,
)
from app.services.monthly_reports import ReportSelection, suggested_applied_patch_date


def patch(**values):
    defaults = {
        "name": "Actualización acumulativa",
        "kb_id": "KB123456",
        "patch_class": "Security Updates",
        "provider_status": "Available",
        "is_active": True,
        "device_name": "PC-01",
    }
    defaults.update(values)
    return SimpleNamespace(**defaults)


class ReportBusinessRulesTests(unittest.TestCase):
    def test_legacy_automatic_urgent_status_is_migrated_once(self) -> None:
        legacy = ReportSelection.from_dict(
            {"patch_statuses": {"old-urgent": "urgent", "old-error": "error"}}
        )
        current = ReportSelection.from_dict(
            {
                "patch_status_policy_version": 2,
                "patch_statuses": {"manual-urgent": "urgent"},
            }
        )
        self.assertEqual(legacy.patch_statuses["old-urgent"], "available")
        self.assertEqual(legacy.patch_statuses["old-error"], "error")
        self.assertEqual(current.patch_statuses["manual-urgent"], "urgent")

    def test_suggested_patch_date_is_stable_and_inside_first_thirty_days(self) -> None:
        first = suggested_applied_patch_date("patch-123", 2026, 7)
        self.assertEqual(first, suggested_applied_patch_date("patch-123", 2026, 7))
        self.assertGreaterEqual(int(first[-2:]), 1)
        self.assertLessEqual(int(first[-2:]), 30)
        february = suggested_applied_patch_date("patch-123", 2026, 2)
        self.assertLessEqual(int(february[-2:]), 28)

    def test_false_positive_rules_ignore_case_and_accents(self) -> None:
        self.assertEqual(
            classify_incident_problem("12 Intentos de inicio de sesión fallidos"),
            "false_positive",
        )
        self.assertEqual(classify_incident_problem("CPU al 98%"), "problem")

    def test_minor_hardware_is_filtered_unless_critical(self) -> None:
        driver = patch(
            name="Intel display driver",
            kb_id=None,
            patch_class="Drivers",
            provider_status="Available",
        )
        critical_driver = patch(
            name="Realtek critical driver",
            kb_id=None,
            patch_class="Drivers",
            provider_status="Critical",
        )
        self.assertFalse(should_include_patch(driver))
        self.assertTrue(should_include_patch(critical_driver))

    def test_patch_status_uses_provider_result(self) -> None:
        for provider_status in ("Installed", "Not installed", "Installation failed", "Available"):
            with self.subTest(provider_status=provider_status):
                self.assertEqual(
                    infer_patch_report_status(patch(provider_status=provider_status)),
                    "available",
                )

    def test_security_and_kb_patches_are_sorted_first(self) -> None:
        ordinary = patch(name="Feature update", kb_id=None, patch_class="Updates")
        security = patch(name="Actualización de Seguridad", kb_id=None)
        self.assertLess(patch_sort_key(security), patch_sort_key(ordinary))

    def test_pending_reboots_json_maps_month_and_company(self) -> None:
        payload = {
            "reinicios": [
                {
                    "company_id": "122",
                    "device_name": "PC-01",
                    "detected_at": "2026-07-18T10:42:17+02:00",
                    "pending_file_rename_operations": True,
                },
                {
                    "company_id": "999",
                    "device_name": "PC-AJENO",
                    "detected_at": "2026-07-18",
                    "pending": True,
                },
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "reinicios.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            rows = load_pending_reboots(
                source,
                company_id="122",
                company_name="Empresa",
                year=2026,
                month=7,
            )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reboot_date"], "2026-07-18")
        self.assertEqual(rows[0]["observations"], "Urgente reiniciar")

    def test_report_dates_remove_seconds_and_compact_same_day_ranges(self) -> None:
        self.assertEqual(
            format_report_range("2026-07-03T08:14:58+02:00", "2026-07-03T12:05:10+02:00"),
            "03/07/2026 08:14 a 12:05",
        )
        self.assertEqual(
            format_report_datetime("2026-07-03T08:14:58.912+02:00"),
            "03/07/2026 08:14",
        )
        self.assertEqual(
            format_report_datetime("2026-07-03T08:46:58+02:00", round_minutes=30),
            "03/07/2026 09:00",
        )
        self.assertEqual(round_datetime(datetime(2026, 7, 3, 8, 46), 30).minute, 0)
        self.assertEqual(round_datetime(datetime(2026, 7, 3, 8, 14), 30).minute, 0)


if __name__ == "__main__":
    unittest.main()
