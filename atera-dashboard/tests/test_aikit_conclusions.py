import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db import Base, get_db
from app.main import app
from app.models import CompanyModel, MonthlyReportModel
from app.services.aikit_conclusions import (
    AIKitConclusionError,
    AIKitConclusionResult,
    build_conclusion_context,
    generate_report_conclusions,
)
from app.services.monthly_reports import MonthlyReportData, ReportSelection


VALID_CONCLUSIONS = (
    "El periodo refleja incidencias seleccionadas relacionadas con rendimiento y "
    "almacenamiento, junto con tareas de mantenimiento todavía pendientes. También "
    "constan actualizaciones aplicadas y equipos que requieren seguimiento por falta "
    "de conexión o reinicio. No se dispone de evidencia suficiente para atribuir "
    "causas a estos eventos. Conviene revisar el borrador frente a las tablas del "
    "informe y confirmar técnicamente cada situación antes de distribuir la versión "
    "definitiva al cliente."
)


def test_settings(**overrides) -> Settings:
    values = {
        "AIKIT_API_KEY": "aik_test",
        "AIKIT_BASE_URL": "https://cms.aikit.es",
        "AIKIT_MODEL": "aikit/expert",
        "AIKIT_TIMEOUT_SECONDS": 90,
        "AIKIT_MAX_TOKENS": 8_000,
        "AIKIT_TEMPERATURE": 0.2,
        "AIKIT_MAX_RETRIES": 0,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


class AIKitConclusionTests(unittest.TestCase):
    def _report_data(self) -> tuple[MonthlyReportData, ReportSelection]:
        alert = SimpleNamespace(
            id="alert-1",
            severity="high",
            alert_type="Rendimiento",
            device_id="private-device-id",
            device_name="PRIVATE-PC-NAME",
        )
        data = MonthlyReportData(
            year=2026,
            month=7,
            period_label="Julio de 2026",
            alerts=[alert],
            snapshot_days=10,
            expected_snapshot_days=20,
        )
        selection = ReportSelection(
            alert_ids={alert.id},
            alert_classifications={alert.id: "problem"},
        )
        return data, selection

    def test_context_contains_only_aggregated_anonymized_data(self) -> None:
        data, selection = self._report_data()

        context = build_conclusion_context(data, selection)
        serialized = json.dumps(context, ensure_ascii=False)

        self.assertEqual(context["alerts"]["selected_total"], 1)
        self.assertEqual(
            context["alerts"]["categories"],
            [{"name": "Rendimiento", "count": 1}],
        )
        self.assertTrue(context["data_coverage"]["is_partial"])
        self.assertNotIn("PRIVATE-PC-NAME", serialized)
        self.assertNotIn("private-device-id", serialized)

    def test_valid_plain_text_response_is_accepted(self) -> None:
        data, selection = self._report_data()

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["Authorization"], "Bearer aik_test")
            sent = json.loads(request.content)
            self.assertEqual(sent["model"], "aikit/expert")
            return httpx.Response(
                200,
                headers={"X-AiKit-Model-Fallback": ""},
                json={
                    "model": "aikit/expert",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": VALID_CONCLUSIONS},
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 90,
                        "total_tokens": 190,
                    },
                },
                request=request,
            )

        async def run_test():
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                return await generate_report_conclusions(
                    data,
                    selection,
                    settings=test_settings(),
                    client=client,
                )

        result = asyncio.run(run_test())

        self.assertEqual(result.text, VALID_CONCLUSIONS)
        self.assertEqual(result.model, "aikit/expert")
        self.assertEqual(result.total_tokens, 190)

    def test_short_or_internal_fragment_is_rejected(self) -> None:
        data, selection = self._report_data()

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "model": "aikit/expert",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": 'incidencias" (17) "de" (18) "almacenamiento"'
                            },
                        }
                    ],
                },
                request=request,
            )

        async def run_test():
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                await generate_report_conclusions(
                    data,
                    selection,
                    settings=test_settings(AIKIT_MODEL="aikit/expert"),
                    client=client,
                )

        with self.assertRaises(AIKitConclusionError):
            asyncio.run(run_test())

    def test_response_near_token_limit_is_rejected_even_if_finish_reason_is_stop(self) -> None:
        data, selection = self._report_data()

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "model": "aikit/expert",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": VALID_CONCLUSIONS},
                        }
                    ],
                    "usage": {"completion_tokens": 7_996},
                },
                request=request,
            )

        async def run_test():
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                await generate_report_conclusions(
                    data,
                    selection,
                    settings=test_settings(),
                    client=client,
                )

        with self.assertRaisesRegex(AIKitConclusionError, "incompletas"):
            asyncio.run(run_test())

    def test_windows_10_selected_adds_lifecycle_facts_and_allows_official_date(self) -> None:
        legacy = SimpleNamespace(
            device_id="private-win10-id",
            os="Microsoft Windows 10 Pro",
            os_version="22H2",
        )
        data = MonthlyReportData(
            year=2026,
            month=7,
            period_label="Julio de 2026",
            legacy_devices=[legacy],
        )
        selection = ReportSelection(legacy_device_ids={legacy.device_id})
        context = build_conclusion_context(data, selection)

        self.assertTrue(context["windows_10"]["selected"])
        self.assertIn(
            "El soporte general de Windows 10 22H2 terminó el 14 de octubre de 2025.",
            context["allowed_facts"],
        )
        self.assertNotIn(legacy.device_id, json.dumps(context, ensure_ascii=False))

        text = (
            "El periodo incluye equipos seleccionados con Windows 10. El soporte general "
            "de Windows 10 22H2 terminó el 14 de octubre de 2025. Las ediciones LTSC "
            "mantienen ciclos distintos y los equipos inscritos en ESU pueden continuar "
            "recibiendo actualizaciones. Por ello, debe verificarse la edición instalada "
            "y la cobertura aplicable en cada equipo antes de valorar su situación de "
            "soporte. No hay otros elementos seleccionados en las secciones de mantenimiento."
        )

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "model": "aikit/expert",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": text},
                        }
                    ],
                },
                request=request,
            )

        async def run_test():
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                return await generate_report_conclusions(
                    data,
                    selection,
                    settings=test_settings(),
                    client=client,
                )

        result = asyncio.run(run_test())
        self.assertIn("14 de octubre de 2025", result.text)

    def test_budget_limit_is_not_retried(self) -> None:
        data, selection = self._report_data()
        calls = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(
                429,
                json={
                    "error": {
                        "type": "rate_limit_error",
                        "code": "MONTHLY_CAP_EXCEEDED",
                        "message": "budget",
                    }
                },
                request=request,
            )

        async def run_test():
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                await generate_report_conclusions(
                    data,
                    selection,
                    settings=test_settings(AIKIT_MAX_RETRIES=2),
                    client=client,
                )

        with self.assertRaisesRegex(AIKitConclusionError, "presupuesto mensual"):
            asyncio.run(run_test())
        self.assertEqual(calls, 1)


class AIKitReportRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_dir.name) / "reports.db"
        self.engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session() as db:
            db.add(CompanyModel(id="company-ai", name="Empresa IA"))
            db.commit()

        def override_get_db():
            with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db

    def tearDown(self) -> None:
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_generate_action_saves_ai_conclusions_in_draft(self) -> None:
        generated = AIKitConclusionResult(
            text=VALID_CONCLUSIONS,
            model="aikit/expert",
            fallback_model=None,
            prompt_tokens=100,
            completion_tokens=90,
            total_tokens=190,
        )
        with patch(
            "app.routes.reports.generate_report_conclusions",
            new=AsyncMock(return_value=generated),
        ) as mocked:
            with TestClient(app) as client:
                response = client.post(
                    "/reports/company-ai/2026/7",
                    data={
                        "action": "generate_conclusions",
                        "prepared_by": "Técnico",
                        "conclusions": "",
                    },
                    follow_redirects=False,
                )
                page = client.get(response.headers["location"])

        self.assertEqual(response.status_code, 303)
        self.assertIn("ai_generated=true", response.headers["location"])
        self.assertEqual(page.status_code, 200)
        self.assertIn("Conclusiones generadas como borrador", page.text)
        self.assertIn(VALID_CONCLUSIONS, page.text)
        self.assertIn("Generar conclusiones con IA", page.text)
        self.assertIn("AIKIT está procesando las conclusiones", page.text)
        self.assertIn("data-ai-processing-status", page.text)
        mocked.assert_awaited_once()
        with self.Session() as db:
            report = db.scalar(
                select(MonthlyReportModel).where(
                    MonthlyReportModel.company_id == "company-ai"
                )
            )
            self.assertEqual(report.status, "draft")
            self.assertEqual(report.conclusions, VALID_CONCLUSIONS)

    def test_generate_action_never_overwrites_existing_conclusions(self) -> None:
        with patch(
            "app.routes.reports.generate_report_conclusions",
            new=AsyncMock(),
        ) as mocked:
            with TestClient(app) as client:
                response = client.post(
                    "/reports/company-ai/2026/7",
                    data={
                        "action": "generate_conclusions",
                        "conclusions": "Conclusión redactada por el técnico.",
                    },
                    follow_redirects=False,
                )

        self.assertEqual(response.status_code, 303)
        self.assertIn("ai_preserved=true", response.headers["location"])
        mocked.assert_not_awaited()
        with self.Session() as db:
            report = db.scalar(
                select(MonthlyReportModel).where(
                    MonthlyReportModel.company_id == "company-ai"
                )
            )
            self.assertEqual(
                report.conclusions,
                "Conclusión redactada por el técnico.",
            )

    def test_generation_error_preserves_draft_and_displays_specific_reason(self) -> None:
        reason = "AIKIT ha devuelto unas conclusiones incompletas."
        with patch(
            "app.routes.reports.generate_report_conclusions",
            new=AsyncMock(side_effect=AIKitConclusionError(reason)),
        ):
            with TestClient(app) as client:
                response = client.post(
                    "/reports/company-ai/2026/7",
                    data={
                        "action": "generate_conclusions",
                        "prepared_by": "Técnico",
                        "conclusions": "",
                    },
                    follow_redirects=False,
                )
                page = client.get(response.headers["location"])

        self.assertEqual(response.status_code, 303)
        self.assertIn("ai_error=true", response.headers["location"])
        self.assertIn(reason, page.text)
        self.assertIn("El borrador se ha guardado", page.text)
        with self.Session() as db:
            report = db.scalar(
                select(MonthlyReportModel).where(
                    MonthlyReportModel.company_id == "company-ai"
                )
            )
            self.assertEqual(report.status, "draft")
            self.assertEqual(report.conclusions, "")
