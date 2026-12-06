"""IC note draft. The recommendation is left for a person.

Narrative is labelled as AI-generated. A draft watermark stays until a person
approves the snapshot the note was rendered from. The PDF is a reading copy
of the same sections.
"""

from datetime import UTC, datetime
from io import BytesIO

from docx import Document
from docx.shared import Pt, RGBColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from ipolens.narrative import SectionDraft
from ipolens.output_templates import OutputTemplateDef
from ipolens.working import WorkingSnapshot

_STAMP = datetime(2026, 12, 6, tzinfo=UTC)


def build_docx(snapshot: WorkingSnapshot, template: OutputTemplateDef, sections: list[SectionDraft]) -> bytes:
    document = Document()
    document.core_properties.author = "IPOLens"
    document.core_properties.title = f"{snapshot.issuer_name} IC note"
    document.core_properties.created = _STAMP
    document.core_properties.modified = _STAMP
    document.add_heading(snapshot.issuer_name, level=0)
    document.add_paragraph(_banner(snapshot, template))
    document.add_paragraph(f"Template {template.code}@{template.version}. Policy {snapshot.policy_version}.")
    for section in sections:
        document.add_heading(section.name, level=1)
        if section.narrative_origin == "system":
            document.add_paragraph(template.label("recommendation_blank", "Recommendation:"))
            document.add_paragraph("")
        if section.narrative_origin == "ai":
            note = document.add_paragraph(template.label("ai_narrative"))
            for run in note.runs:
                run.italic = True
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        document.add_paragraph(section.narrative or template.label("no_figures"))
        rows = [("Verified fact", item) for item in section.verified_facts]
        rows.extend(("Calculated", item) for item in section.calculated_facts)
        if rows:
            table = document.add_table(rows=1, cols=4)
            headers = table.rows[0].cells
            for index, title in enumerate(("Kind", "Item", "Value", "Source")):
                headers[index].text = title
            for kind, item in rows:
                cells = table.add_row().cells
                cells[0].text = kind
                cells[1].text = str(item.get("label") or "")
                cells[2].text = "" if item.get("value") is None else str(item.get("value"))
                source = item.get("source") or ""
                page = item.get("page") or ""
                cells[3].text = f"{source} p. {page}".strip()
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pdf(snapshot: WorkingSnapshot, template: OutputTemplateDef, sections: list[SectionDraft]) -> bytes:
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    story = [
        Paragraph(_xml(snapshot.issuer_name), styles["Title"]),
        Paragraph(_xml(_banner(snapshot, template)), styles["Italic"]),
        Spacer(1, 12),
    ]
    for section in sections:
        story.append(Paragraph(_xml(section.name), styles["Heading1"]))
        if section.narrative_origin == "ai":
            story.append(Paragraph(_xml(template.label("ai_narrative")), styles["Italic"]))
        if section.narrative_origin == "system":
            story.append(
                Paragraph(_xml(template.label("recommendation_blank", "Recommendation:")), styles["Normal"])
            )
        story.append(Paragraph(_xml(section.narrative or template.label("no_figures")), styles["Normal"]))
        story.append(Spacer(1, 8))
    SimpleDocTemplate(buffer, pagesize=A4).build(story)
    return buffer.getvalue()


def _banner(snapshot: WorkingSnapshot, template: OutputTemplateDef) -> str:
    if snapshot.approved:
        return template.label("approved_note")
    return template.label("draft_watermark")


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
