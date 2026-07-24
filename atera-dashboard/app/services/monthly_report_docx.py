from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import re
import unicodedata

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.shared import Inches, Pt, RGBColor


def generate_monthly_report_docx(frozen: dict, template_path: Path, output_dir: Path) -> Path:
    if not template_path.is_file():
        raise FileNotFoundError(f"No se encuentra la plantilla Word: {template_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    company_name = str(frozen["company_name"])
    output_path = output_dir / (
        f"{_safe_filename(company_name)}.{int(frozen['month']):02d}.{int(frozen['year'])}.docx"
    )

    document = Document(str(template_path))
    _split_cover_section(document)
    _make_body_header_inline(document)
    _fill_cover(document, company_name, str(frozen["period_label"]))
    _replace_xml_text(document, "[cliente indicado en la portada]", company_name)
    _replace_xml_text(
        document,
        "Revisión de Antivirus, software antispyware y firewall",
        "Observaciones y conclusiones",
    )

    summary_heading = _find_paragraph(document, "Resumen ejecutivo")
    summary = _executive_summary(frozen)
    summary_anchor = _insert_paragraph_after(summary_heading, summary)
    if frozen.get("conclusions"):
        _insert_paragraph_after(summary_anchor, str(frozen["conclusions"]))

    alert_heading = _find_paragraph(document, "Alertas")
    alert_heading.paragraph_format.page_break_before = True
    alert_table = document.tables[0]
    patch_table = document.tables[1]
    _fill_alert_table(alert_table, frozen.get("alerts", []))
    _fill_patch_table(patch_table, frozen.get("patches", []))

    reboot_heading = _find_paragraph(document, "Reinicios pendientes")
    offline_heading = _insert_subheading_before(reboot_heading, "Equipos sin conexión")
    offline_rows = [
        (
            item["device_name"],
            str(item.get("status") or "offline").upper(),
            _format_datetime(item.get("last_seen")),
            "Revisar si el equipo sigue en servicio.",
        )
        for item in frozen.get("offline_devices", [])
    ]
    if not offline_rows:
        offline_rows = [("-", "Sin equipos seleccionados", "-", "-")]
    _clone_table_after(
        offline_heading,
        alert_table,
        ("EQUIPO/NOMBRE", "ESTADO", "ÚLTIMA CONEXIÓN", "OBSERVACIONES"),
        offline_rows,
    )

    reboot_rows = [
        (
            item["device_name"],
            _format_date(item.get("reboot_date") or item.get("last_reboot_at")),
            str(item.get("status") or "Pendiente de reinicio"),
            str(item.get("observations") or ""),
        )
        for item in frozen.get("reboot_devices", [])
    ]
    if not reboot_rows:
        if frozen.get("pending_reboots") is None:
            reboot_rows = [
                ("-", "Dato no disponible", "Sin confirmar", "Atera no informa este campo")
            ]
        else:
            reboot_rows = [("-", "Sin reinicios pendientes", "-", "-")]
    _clone_table_after(
        reboot_heading,
        alert_table,
        ("EQUIPO/NOMBRE", "REINICIO PTE.", "ESTADO", "OBSERVACIONES"),
        reboot_rows,
    )

    legacy_heading = _find_paragraph(document, "Recomendaciones a tener en cuenta (Windows 10)")
    legacy_count = len(frozen.get("legacy_devices", []))
    legacy_text = (
        f"Se han identificado {legacy_count} equipos con versiones antiguas de Windows. "
        "Se recomienda planificar su actualización a una versión con soporte."
        if legacy_count
        else "No se han seleccionado sistemas Windows antiguos para este informe."
    )
    _insert_paragraph_after(legacy_heading, legacy_text)

    observations_heading = _find_paragraph(document, "Observaciones y conclusiones")
    _set_section_spacing(observations_heading)
    report_date_anchor = _insert_paragraph_after(
        observations_heading,
        f"Fecha del informe: {_format_date(frozen.get('closed_at'))}",
    )
    observations = str(frozen.get("observations") or "Sin observaciones adicionales.")
    observations_anchor = _insert_paragraph_after(report_date_anchor, observations)
    if frozen.get("conclusions"):
        _insert_paragraph_after(observations_anchor, str(frozen["conclusions"]))

    visits_heading = _find_paragraph(document, "Visitas realizadas a las instalaciones del cliente")
    _set_section_spacing(visits_heading)
    visits = str(frozen.get("visits") or "No se han registrado visitas durante el periodo.")
    _insert_paragraph_after(visits_heading, visits)
    if frozen.get("prepared_by"):
        _insert_signature_before(
            _find_paragraph(document, "Dpto. Ciberseguridad"),
            str(frozen["prepared_by"]),
        )

    _remove_empty_body_paragraphs(document)
    _enable_field_updates(document)
    document.core_properties.title = f"Informe mensual de seguridad - {company_name}"
    document.core_properties.subject = str(frozen["period_label"])
    document.core_properties.author = "Dpto. Ciberseguridad - eComputer"
    document.save(output_path)
    return output_path


def _find_paragraph(document: Document, text: str) -> Paragraph:
    for paragraph in document.paragraphs:
        if paragraph.text.strip() == text:
            return paragraph
    raise ValueError(f"La plantilla no contiene la sección: {text}")


def _insert_paragraph_after(paragraph: Paragraph, text: str, style: str = "Normal") -> Paragraph:
    element = OxmlElement("w:p")
    paragraph._p.addnext(element)
    inserted = Paragraph(element, paragraph._parent)
    try:
        inserted.style = style
    except KeyError:
        inserted.style = "Normal"
    run = inserted.add_run(text)
    run.font.size = Pt(10)
    inserted.paragraph_format.space_after = Pt(6)
    return inserted


def _insert_items_after(paragraph: Paragraph, items: list[str], empty_text: str) -> None:
    anchor = paragraph
    if not items:
        _insert_paragraph_after(anchor, empty_text)
        return
    for item in reversed(items):
        _insert_paragraph_after(anchor, item, "List Bullet")


def _fill_alert_table(table, alerts: list[dict]) -> None:
    _reset_table(table)
    _set_table_headers(table, ("EQUIPO/NOMBRE", "PROBLEMA", "ESTADO", "FECHA Y HORA"))
    rows = [
        (
            item["device_name"],
            item.get("problem") or item["title"],
            _incident_status(item.get("report_status")),
            _incident_period(item),
        )
        for item in alerts
    ]
    if not rows:
        rows = [("-", "Sin incidencias seleccionadas", "-", "-")]
    for values in rows:
        _add_table_row(table, values)


def _fill_patch_table(table, patches: list[dict]) -> None:
    _reset_table(table)
    _set_table_headers(table, ("EQUIPO/NOMBRE", "PARCHE/ACTUALIZACIÓN", "ESTADO"))
    rows = [
        (
            item["device_name"],
            f"{item.get('kb_id') or 'Sin KB'} - {item['name']}",
            _patch_report_status(item),
        )
        for item in patches
    ]
    if not rows:
        rows = [("-", "Sin parches seleccionados", "-")]
    for values in rows:
        _add_table_row(table, values)


def _reset_table(table) -> None:
    while len(table.rows) > 1:
        table._tbl.remove(table.rows[-1]._tr)
    header_properties = table.rows[0]._tr.get_or_add_trPr()
    if header_properties.find(qn("w:tblHeader")) is None:
        header_properties.append(OxmlElement("w:tblHeader"))


def _set_table_headers(table, values) -> None:
    for cell, value in zip(table.rows[0].cells, values, strict=True):
        cell.text = str(value)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.space_after = Pt(0)
            for run in paragraph.runs:
                run.bold = True
                run.font.size = Pt(8.5)


def _clone_table_after(paragraph: Paragraph, source_table, headers, rows) -> Table:
    table_element = deepcopy(source_table._tbl)
    paragraph._p.addnext(table_element)
    table = Table(table_element, paragraph._parent)
    _reset_table(table)
    _set_table_headers(table, headers)
    for values in rows:
        _add_table_row(table, values)
    return table


def _insert_subheading_before(paragraph: Paragraph, text: str) -> Paragraph:
    element = OxmlElement("w:p")
    paragraph._p.addprevious(element)
    inserted = Paragraph(element, paragraph._parent)
    inserted.style = "Normal"
    inserted.paragraph_format.space_before = Pt(16)
    inserted.paragraph_format.space_after = Pt(7)
    inserted.paragraph_format.keep_with_next = True
    run = inserted.add_run(text)
    run.bold = True
    run.font.size = Pt(12)
    run.font.color.rgb = RGBColor(68, 114, 196)
    return inserted


def _set_section_spacing(paragraph: Paragraph) -> None:
    paragraph.paragraph_format.space_before = Pt(24)
    paragraph.paragraph_format.space_after = Pt(10)
    paragraph.paragraph_format.keep_with_next = True


def _add_table_row(table, values) -> None:
    row = table.add_row()
    row.height = None
    for cell, value in zip(row.cells, values, strict=True):
        cell.text = str(value)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.space_after = Pt(0)
            for run in paragraph.runs:
                run.font.size = Pt(8.5)


def _insert_signature_before(paragraph: Paragraph, prepared_by: str) -> Paragraph:
    element = OxmlElement("w:p")
    paragraph._p.addprevious(element)
    inserted = Paragraph(element, paragraph._parent)
    inserted.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    inserted.paragraph_format.keep_with_next = True
    inserted.paragraph_format.space_before = Pt(36)
    inserted.paragraph_format.space_after = Pt(6)
    run = inserted.add_run(f"{prepared_by} · Técnico responsable")
    run.bold = True
    run.font.size = Pt(12)
    return inserted


def _remove_empty_body_paragraphs(document: Document) -> None:
    for paragraph in list(document.paragraphs[2:]):
        if paragraph.text.strip():
            continue
        if paragraph._p.xpath(".//w:drawing | .//w:pict | .//w:txbxContent"):
            continue
        if paragraph._p.xpath("./w:pPr/w:sectPr | .//w:bookmarkStart"):
            continue
        paragraph._element.getparent().remove(paragraph._element)


def _fill_cover(document: Document, company_name: str, period_label: str) -> None:
    title_nodes = document.element.xpath(".//w:t[text()='INFORME MENSUAL DE SEGURIDAD']")
    for title_node in title_nodes:
        run = title_node.getparent()
        detail_run = OxmlElement("w:r")
        run_properties = run.find(qn("w:rPr"))
        if run_properties is not None:
            detail_properties = deepcopy(run_properties)
            for size_name in ("w:sz", "w:szCs"):
                size = detail_properties.find(qn(size_name))
                if size is None:
                    size = OxmlElement(size_name)
                    detail_properties.append(size)
                size.set(qn("w:val"), "20")
            detail_run.append(detail_properties)
        company_text = OxmlElement("w:t")
        company_text.text = f"{company_name.upper()} · {period_label.upper()}"
        detail_run.append(company_text)
        detail_run.append(OxmlElement("w:br"))
        run.addprevious(detail_run)


def _replace_xml_text(document: Document, old: str, new: str) -> None:
    for node in document.element.xpath(".//w:t"):
        if node.text and old in node.text:
            node.text = node.text.replace(old, new)


def _enable_field_updates(document: Document) -> None:
    settings = document.settings.element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")


def _split_cover_section(document: Document) -> None:
    body_section_properties = document.sections[-1]._sectPr
    cover_section_properties = deepcopy(body_section_properties)
    for reference_name in ("w:headerReference", "w:footerReference"):
        for reference in cover_section_properties.findall(qn(reference_name)):
            cover_section_properties.remove(reference)
    section_type = cover_section_properties.find(qn("w:type"))
    if section_type is None:
        section_type = OxmlElement("w:type")
        cover_section_properties.insert(0, section_type)
    section_type.set(qn("w:val"), "nextPage")

    cover_paragraph = document.paragraphs[1]
    for page_break in cover_paragraph._p.xpath(".//w:br[@w:type='page']"):
        page_break.getparent().remove(page_break)
    paragraph_properties = cover_paragraph._p.get_or_add_pPr()
    paragraph_properties.append(cover_section_properties)

    title_page = body_section_properties.find(qn("w:titlePg"))
    if title_page is not None:
        body_section_properties.remove(title_page)
    settings = document.settings.element
    even_and_odd = settings.find(qn("w:evenAndOddHeaders"))
    if even_and_odd is not None:
        settings.remove(even_and_odd)


def _make_body_header_inline(document: Document) -> None:
    section = document.sections[-1]
    header = section.header
    image_relationship = next(
        (item for item in header.part.rels.values() if item.reltype == RT.IMAGE),
        None,
    )
    if image_relationship is None:
        raise ValueError("La cabecera de la plantilla no contiene la imagen corporativa")
    image_blob = image_relationship.target_part.blob

    for child in list(header._element):
        header._element.remove(child)
    paragraph = header.add_paragraph()
    paragraph.paragraph_format.left_indent = -section.left_margin
    paragraph.paragraph_format.right_indent = -section.right_margin
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run()
    run.add_picture(BytesIO(image_blob), width=section.page_width, height=Inches(0.88))

    # La plantilla distingue cabeceras pares, impares y de primera pagina.
    # Las tres variantes del cuerpo apuntan a la misma parte para que Word no
    # deje paginas alternas sin cabecera y sin duplicar contenido en el DOCX.
    document.settings.odd_and_even_pages_header_footer = True
    section.different_first_page_header_footer = True
    section_properties = section._sectPr
    default_reference = next(
        (
            item
            for item in section_properties.findall(qn("w:headerReference"))
            if item.get(qn("w:type")) == "default"
        ),
        None,
    )
    if default_reference is None:
        raise ValueError("No se encuentra la referencia a la cabecera corporativa")
    relationship_id = default_reference.get(qn("r:id"))
    for reference in section_properties.findall(qn("w:headerReference")):
        section_properties.remove(reference)
    for header_type in ("default", "even", "first"):
        reference = OxmlElement("w:headerReference")
        reference.set(qn("w:type"), header_type)
        reference.set(qn("r:id"), relationship_id)
        section_properties.insert(0, reference)
    section.header_distance = 0


def _executive_summary(frozen: dict) -> str:
    reboot_text = (
        "dato de reinicios pendientes no disponible"
        if frozen.get("pending_reboots") is None
        else f"{len(frozen.get('reboot_devices', []))} reinicios pendientes"
    )
    return (
        f"El presente informe recoge la situación observada durante {frozen['period_label']} para "
        f"{frozen['company_name']}. Se incluyen {len(frozen.get('alerts', []))} incidencias, "
        f"{len(frozen.get('available_patches', []))} actualizaciones disponibles, "
        f"{len(frozen.get('applied_patches', []))} aplicadas durante el mes, "
        f"{len(frozen.get('offline_devices', []))} equipos desconectados, "
        f"{reboot_text} y "
        f"{len(frozen.get('legacy_devices', []))} sistemas antiguos seleccionados por el técnico."
    )


def _status_label(value: str | None) -> str:
    return {"open": "Abierta", "resolved": "Resuelta", "unknown": "Sin clasificar"}.get(
        value or "unknown", value or "Sin clasificar"
    )


def _severity_label(value: str | None) -> str:
    return {
        "critical": "Crítica",
        "high": "Alta",
        "medium": "Media",
        "low": "Baja",
        "unknown": "Sin clasificar",
    }.get(value or "unknown", value or "Sin clasificar")


def _format_datetime(value: str | None) -> str:
    if not value:
        return "N/D"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    madrid_offset = 2 if 4 <= parsed.month <= 10 else 1
    parsed = parsed.astimezone(timezone(timedelta(hours=madrid_offset)))
    return parsed.strftime("%d/%m/%Y %H:%M")


def _format_date(value: str | None) -> str:
    if not value:
        return "N/D"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    madrid_offset = 2 if 4 <= parsed.month <= 10 else 1
    parsed = parsed.astimezone(timezone(timedelta(hours=madrid_offset)))
    return parsed.strftime("%d/%m/%Y")


def _patch_report_status(item: dict) -> str:
    status = item.get("report_status")
    if status == "applied":
        applied_at = _format_date(item.get("applied_at"))
        return f"ACTUALIZADO ({applied_at})" if applied_at != "N/D" else "ACTUALIZADO"
    labels = {
        "available": "DISPONIBLE",
        "update": "ACTUALIZAR",
        "urgent": "URGENTE ACTUALIZAR",
        "error": "ERROR DE ACTUALIZACIÓN",
    }
    if status in labels:
        return labels[status]
    return item.get("provider_status") or "Sin estado"


def _incident_status(value: str | None) -> str:
    return "Falso positivo" if value == "false_positive" else "Problema"


def _incident_period(item: dict) -> str:
    start = _parse_madrid_datetime(item.get("created_at"))
    if start is None:
        return "N/D"
    if int(item.get("occurrences") or 1) <= 1:
        return start.strftime("%d/%m/%Y %H:%M:%S")
    end = _parse_madrid_datetime(item.get("resolved_at"))
    if end is None:
        return start.strftime("%d/%m/%Y %H:%M")
    if end.date() == start.date():
        return f"{start:%d/%m/%Y %H:%M} a {end:%H:%M}"
    return f"{start:%d/%m/%Y %H:%M} a {end:%d/%m/%Y %H:%M}"


def _parse_madrid_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    madrid_offset = 2 if 4 <= parsed.month <= 10 else 1
    return parsed.astimezone(timezone(timedelta(hours=madrid_offset)))


def _safe_filename(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", normalized).strip("-.")
    return cleaned.lower() or "empresa"
