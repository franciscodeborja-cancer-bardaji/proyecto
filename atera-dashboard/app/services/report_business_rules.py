"""Reglas editables que aproximan el criterio de un analista.

Las funciones de este modulo solo proponen valores para el borrador. La
seleccion que guarde un tecnico siempre prevalece al cerrar el informe.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Protocol


class PatchLike(Protocol):
    name: str
    kb_id: str | None
    patch_class: str | None
    provider_status: str
    is_active: bool


# Para ampliar la clasificacion basta con anadir otra frase normalizada.
FALSE_POSITIVE_PROBLEM_RULES: dict[str, str] = {
    "intentos de inicio de sesion fallidos": "Actividad de autenticacion repetida",
    "intentos fallidos de inicio de sesion": "Actividad de autenticacion repetida",
}

# Actualizaciones de hardware que normalmente no aportan valor al informe.
MINOR_HARDWARE_MARKERS = (
    "intel",
    "realtek",
    "driver",
    "controlador",
    "firmware",
    "bluetooth",
    "display adapter",
)
CRITICAL_MARKERS = ("critical", "critica", "critico", "urgente", "security", "seguridad")

PATCH_STATUS_RULES: dict[str, set[str]] = {
    "urgent": {
        "available",
        "missing",
        "needed",
        "not installed",
        "notinstalled",
        "pending",
        "required",
    },
    "applied": {
        "applied",
        "complete",
        "completed",
        "installed",
        "success",
        "succeeded",
        "up to date",
        "updated",
    },
    "error": {
        "error",
        "failed",
        "failure",
        "install failed",
        "installation failed",
        "unsuccessful",
    },
}


def normalize_rule_text(value: object) -> str:
    """Normaliza mayusculas y acentos sin alterar el texto que se mostrara."""
    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(ascii_text.casefold().split())


def classify_incident_problem(problem: str) -> str:
    """Devuelve ``false_positive`` cuando el problema coincide con una regla."""
    normalized = normalize_rule_text(problem)
    if any(phrase in normalized for phrase in FALSE_POSITIVE_PROBLEM_RULES):
        return "false_positive"
    return "problem"


def is_critical_patch(patch: PatchLike) -> bool:
    text = _patch_search_text(patch)
    return any(marker in text for marker in CRITICAL_MARKERS)


def is_priority_patch(patch: PatchLike) -> bool:
    """Prioriza KB y seguridad, incluso si el nombre procede de hardware."""
    text = _patch_search_text(patch)
    has_kb = bool((patch.kb_id or "").strip()) or bool(re.search(r"\bkb\d+\b", text))
    return has_kb or "seguridad" in text or "security" in text


def should_include_patch(patch: PatchLike) -> bool:
    """Excluye drivers menores salvo que la fuente los marque como criticos."""
    text = _patch_search_text(patch)
    minor_hardware = any(marker in text for marker in MINOR_HARDWARE_MARKERS)
    return not minor_hardware or is_critical_patch(patch)


def patch_sort_key(patch: PatchLike) -> tuple[int, int, str, str]:
    """Coloca primero seguridad/KB, despues elementos criticos y luego el resto."""
    return (
        0 if is_priority_patch(patch) else 1,
        0 if is_critical_patch(patch) else 1,
        normalize_rule_text(getattr(patch, "device_name", "")),
        normalize_rule_text(patch.name),
    )


def infer_patch_report_status(patch: PatchLike) -> str:
    """Mapea el estado de la fuente a los tres resultados del informe.

    Un parche que sigue pendiente se considera urgente; si la fuente confirma
    instalacion se marca actualizado y los estados de fallo se conservan como
    error. Los textos desconocidos se tratan de forma conservadora como
    pendientes urgentes.
    """
    status = normalize_rule_text(patch.provider_status)
    if any(status == item or item in status for item in PATCH_STATUS_RULES["error"]):
        return "error"
    # Se comprueba antes de "installed" para no confundir "not installed".
    if any(status == item or item in status for item in PATCH_STATUS_RULES["urgent"]):
        return "urgent"
    if any(status == item or item in status for item in PATCH_STATUS_RULES["applied"]):
        return "applied"
    return "urgent"


def _patch_search_text(patch: PatchLike) -> str:
    return normalize_rule_text(
        " ".join(
            (
                patch.name or "",
                patch.kb_id or "",
                patch.patch_class or "",
                patch.provider_status or "",
            )
        )
    )
