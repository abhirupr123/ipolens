"""Exception report and audit export. Both are reads. Neither writes a second log."""

import csv
import io
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ipolens.domain import hierarchy_names
from ipolens.models import AuditEvent, Document, ExceptionComment, ExceptionReport, ExtractedField, utcnow


def exception_report(session: Session, deal_id: uuid.UUID, hierarchy: str) -> dict[str, Any]:
    rows = session.scalars(
        select(ExceptionReport)
        .where(ExceptionReport.deal_id == deal_id)
        .order_by(ExceptionReport.created_at, ExceptionReport.id)
    ).all()
    comments = session.scalars(
        select(ExceptionComment)
        .where(ExceptionComment.deal_id == deal_id)
        .order_by(ExceptionComment.created_at)
    ).all()
    by_exception: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for comment in comments:
        by_exception.setdefault(comment.exception_id, []).append(
            {
                "id": str(comment.id),
                "body": comment.body,
                "author_id": str(comment.author_id),
                "created_at": comment.created_at.isoformat(),
            }
        )
    counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []
    open_critical = 0
    for row in rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
        if row.status == "open" and row.severity == "critical":
            open_critical += 1
        suggestion = row.details.get("suggestion")
        items.append(
            {
                "id": str(row.id),
                "kind": row.kind,
                "severity": row.severity,
                "status": row.status,
                "summary": row.summary,
                "details": row.details,
                "suggestion": suggestion,
                "resolution_value": row.resolution_value,
                "resolution_rationale": row.resolution_rationale,
                "resolved_by": None if row.resolved_by is None else str(row.resolved_by),
                "resolved_at": None if row.resolved_at is None else row.resolved_at.isoformat(),
                "related_document_id": None
                if row.related_document_id is None
                else str(row.related_document_id),
                "related_field_id": None if row.related_field_id is None else str(row.related_field_id),
                "related_calculation_id": None
                if row.related_calculation_id is None
                else str(row.related_calculation_id),
                "related_policy_check_id": None
                if row.related_policy_check_id is None
                else str(row.related_policy_check_id),
                "comments": by_exception.get(row.id, []),
                "created_at": row.created_at.isoformat(),
            }
        )
    return {
        "deal_id": str(deal_id),
        "generated_at": utcnow().isoformat(),
        "source_hierarchy": list(hierarchy_names(hierarchy)),
        "open_critical": open_critical,
        "counts_by_kind": counts,
        "exceptions": items,
    }


def exception_report_csv(report: dict[str, Any]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=[
            "id",
            "kind",
            "severity",
            "status",
            "summary",
            "suggestion_field_id",
            "suggestion_document_type",
            "resolution_rationale",
            "related_field_id",
            "related_document_id",
            "related_calculation_id",
            "related_policy_check_id",
            "created_at",
        ],
    )
    writer.writeheader()
    for item in report["exceptions"]:
        suggestion = item.get("suggestion") or {}
        writer.writerow(
            {
                "id": item["id"],
                "kind": item["kind"],
                "severity": item["severity"],
                "status": item["status"],
                "summary": item["summary"],
                "suggestion_field_id": suggestion.get("field_id") or "",
                "suggestion_document_type": suggestion.get("document_type") or "",
                "resolution_rationale": item.get("resolution_rationale") or "",
                "related_field_id": item.get("related_field_id") or "",
                "related_document_id": item.get("related_document_id") or "",
                "related_calculation_id": item.get("related_calculation_id") or "",
                "related_policy_check_id": item.get("related_policy_check_id") or "",
                "created_at": item["created_at"],
            }
        )
    return buffer.getvalue()


def audit_export(session: Session, deal_id: uuid.UUID) -> dict[str, Any]:
    events = session.scalars(
        select(AuditEvent).where(AuditEvent.deal_id == deal_id).order_by(AuditEvent.seq)
    ).all()
    fields = {
        field.id: field
        for field in session.scalars(select(ExtractedField).where(ExtractedField.deal_id == deal_id)).all()
    }
    documents = {
        document.id: document
        for document in session.scalars(select(Document).where(Document.deal_id == deal_id)).all()
    }
    rows = [_audit_row(event, fields, documents) for event in events]
    return {"deal_id": str(deal_id), "events": rows}


def audit_export_csv(payload: dict[str, Any]) -> str:
    buffer = io.StringIO()
    fieldnames = [
        "source_file",
        "page_or_section",
        "original_value",
        "revised_value",
        "actor",
        "action",
        "rationale",
        "timestamp",
        "before",
        "after",
        "version",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for event in payload["events"]:
        writer.writerow({name: event.get(name) or "" for name in fieldnames})
    return buffer.getvalue()


def _audit_row(
    event: AuditEvent,
    fields: dict[uuid.UUID, ExtractedField],
    documents: dict[uuid.UUID, Document],
) -> dict[str, Any]:
    after = event.after or {}
    before = event.before or {}
    source_file = str(after.get("filename") or "")
    page = after.get("page")
    section = after.get("section")
    page_or_section = ""
    if page:
        page_or_section = f"p.{page}"
    if section:
        page_or_section = f"{page_or_section} {section}".strip()
    original = str(
        after.get("original_value") or before.get("value_text") or before.get("value_numeric") or ""
    )
    revised = str(after.get("revised_value") or after.get("value_text") or after.get("value_numeric") or "")
    version = "" if after.get("version") is None else str(after.get("version"))
    if event.entity_type == "extracted_field":
        field = fields.get(event.entity_id)
        if field is not None:
            document = documents.get(field.document_id)
            if document is not None and not source_file:
                source_file = document.filename
                version = version or str(document.version)
            if not page_or_section:
                if field.citation_page_number:
                    page_or_section = f"p.{field.citation_page_number}"
                if field.citation_section:
                    page_or_section = f"{page_or_section} {field.citation_section}".strip()
            if not revised:
                revised = field.value_text or (_fmt(field.value_numeric) or "")
            parent = fields.get(field.supersedes_field_id) if field.supersedes_field_id else None
            if parent is not None and not original:
                original = parent.value_text or (_fmt(parent.value_numeric) or "")
    elif event.entity_type == "document":
        document = documents.get(event.entity_id)
        if document is not None:
            source_file = source_file or document.filename
            version = version or str(document.version)
    actor = "system" if event.actor_type == "system" else f"{event.actor_role or 'user'}:{event.actor_id}"
    return {
        "source_file": source_file,
        "page_or_section": page_or_section,
        "original_value": original,
        "revised_value": revised,
        "actor": actor,
        "action": event.action,
        "rationale": event.reason or "",
        "timestamp": event.occurred_at.isoformat(),
        "before": _json(before),
        "after": _json(after),
        "version": version,
    }


def _json(value: dict[str, Any] | None) -> str:
    if not value:
        return ""
    import json

    return json.dumps(value, sort_keys=True, default=str)


def _fmt(value: object) -> str | None:
    if value is None:
        return None
    return format(value, "f")  # type: ignore[arg-type]
