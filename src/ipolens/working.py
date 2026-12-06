"""The snapshot a render reads. The deal version is a hash of that snapshot.

A correction, a new calculation, a policy result, an exception status, a
source timestamp, or an approval changes the hash. The render job is
idempotent on that hash together with the policy version and the template
version.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ipolens.models import (
    Approval,
    AuditEvent,
    Calculation,
    Deal,
    DealInput,
    Document,
    ExceptionReport,
    ExtractedField,
    PolicyCheck,
    PolicyRun,
    User,
)


@dataclass(frozen=True, slots=True)
class FactView:
    id: str
    name: str
    numeric: Decimal | None
    text: str | None
    unit: str | None
    period: str | None
    entity: str | None
    source_file: str
    page: str
    quote: str
    confidence: str
    validation_status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MetricView:
    id: str
    formula_id: str
    period: str
    numeric: Decimal | None
    unit: str | None
    status: str
    reason: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CheckView:
    id: str
    rule_code: str
    clause: str
    threshold: str
    actual_text: str | None
    actual_numeric: Decimal | None
    status: str
    reviewer_note: str | None
    details: dict
    created_at: datetime


@dataclass(frozen=True, slots=True)
class InputView:
    id: str
    name: str
    numeric: Decimal | None
    text: str | None
    unit: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ExceptionView:
    id: str
    kind: str
    severity: str
    status: str
    summary: str
    rationale: str | None


@dataclass(frozen=True, slots=True)
class SourceView:
    id: str
    filename: str
    document_type: str
    version: int
    source_rank: int
    captured_at: str | None
    sha256: str
    is_current: bool


@dataclass(frozen=True, slots=True)
class AuditView:
    action: str
    actor: str
    occurred_at: str
    entity_type: str
    reason: str | None


@dataclass(frozen=True, slots=True)
class WorkingSnapshot:
    deal_id: str
    issuer_name: str
    issue_type: str
    reference_code: str | None
    deal_version: str
    policy_version: str
    approved: bool
    facts: tuple[FactView, ...]
    metrics: tuple[MetricView, ...]
    checks: tuple[CheckView, ...]
    inputs: tuple[InputView, ...]
    exceptions: tuple[ExceptionView, ...]
    sources: tuple[SourceView, ...]
    audit: tuple[AuditView, ...]

    def fact(self, name: str, period: str | None = None, entity: str | None = None) -> FactView | None:
        matches = [
            item
            for item in self.facts
            if item.name == name
            and (period is None or item.period == period)
            and (entity is None or item.entity == entity)
        ]
        if len(matches) != 1:
            return None
        return matches[0]

    def facts_named(self, name: str) -> list[FactView]:
        return [item for item in self.facts if item.name == name]

    def metric(self, formula_id: str, period: str | None = None) -> MetricView | None:
        matches = [
            item
            for item in self.metrics
            if item.formula_id == formula_id and (period is None or item.period == period)
        ]
        if period is None and len(matches) != 1:
            return None
        return matches[0] if len(matches) == 1 else None


def load_snapshot(session: Session, deal_id: uuid.UUID) -> WorkingSnapshot:
    deal = session.get(Deal, deal_id)
    if deal is None:
        raise ValueError("deal missing")
    documents = list(session.scalars(select(Document).where(Document.deal_id == deal_id)).all())
    by_document = {document.id: document for document in documents}
    fields = list(
        session.scalars(
            select(ExtractedField).where(
                ExtractedField.deal_id == deal_id,
                ExtractedField.is_current.is_(True),
            )
        ).all()
    )
    calculations = list(
        session.scalars(
            select(Calculation).where(Calculation.deal_id == deal_id, Calculation.is_current.is_(True))
        ).all()
    )
    checks = list(
        session.scalars(
            select(PolicyCheck).where(PolicyCheck.deal_id == deal_id, PolicyCheck.is_current.is_(True))
        ).all()
    )
    inputs = list(
        session.scalars(
            select(DealInput).where(DealInput.deal_id == deal_id, DealInput.is_current.is_(True))
        ).all()
    )
    exceptions = list(
        session.scalars(select(ExceptionReport).where(ExceptionReport.deal_id == deal_id)).all()
    )
    events = list(
        session.scalars(
            select(AuditEvent).where(AuditEvent.deal_id == deal_id).order_by(AuditEvent.seq).limit(200)
        ).all()
    )
    users = {
        user.id: user.email
        for user in session.scalars(
            select(User).where(User.id.in_({event.actor_id for event in events if event.actor_id}))
        ).all()
    }
    approval = session.scalar(
        select(Approval).where(Approval.deal_id == deal_id, Approval.is_current.is_(True))
    )
    run = session.scalar(
        select(PolicyRun).where(PolicyRun.deal_id == deal_id).order_by(PolicyRun.created_at.desc())
    )
    policy_version = "none" if run is None else f"{run.policy_code}@{run.policy_version}"
    facts = tuple(sorted((_fact(row, by_document) for row in fields), key=lambda item: item.id))
    metrics = tuple(
        sorted(
            (
                MetricView(
                    id=str(row.id),
                    formula_id=row.formula_id,
                    period=row.period or "",
                    numeric=row.result_numeric,
                    unit=row.unit,
                    status=row.exception_status,
                    reason=row.blocked_reason,
                    created_at=row.created_at,
                )
                for row in calculations
            ),
            key=lambda item: item.id,
        )
    )
    check_views = tuple(
        sorted(
            (
                CheckView(
                    id=str(row.id),
                    rule_code=row.rule_code,
                    clause=row.policy_clause,
                    threshold=row.threshold_text,
                    actual_text=row.actual_value_text,
                    actual_numeric=row.actual_value_numeric,
                    status=row.status,
                    reviewer_note=row.reviewer_note,
                    details=dict(row.details or {}),
                    created_at=row.created_at,
                )
                for row in checks
            ),
            key=lambda item: item.id,
        )
    )
    input_views = tuple(
        sorted(
            (
                InputView(
                    id=str(row.id),
                    name=row.name,
                    numeric=row.value_numeric,
                    text=row.value_text,
                    unit=row.unit,
                    created_at=row.created_at,
                )
                for row in inputs
            ),
            key=lambda item: item.id,
        )
    )
    exception_views = tuple(
        sorted(
            (
                ExceptionView(
                    id=str(row.id),
                    kind=row.kind,
                    severity=row.severity,
                    status=row.status,
                    summary=row.summary,
                    rationale=row.resolution_rationale,
                )
                for row in exceptions
            ),
            key=lambda item: item.id,
        )
    )
    source_views = tuple(
        sorted(
            (
                SourceView(
                    id=str(row.id),
                    filename=row.filename,
                    document_type=row.document_type,
                    version=row.version,
                    source_rank=row.source_rank,
                    captured_at=None
                    if row.source_retrieved_at is None
                    else row.source_retrieved_at.isoformat(),
                    sha256=row.sha256,
                    is_current=row.is_current,
                )
                for row in documents
            ),
            key=lambda item: item.id,
        )
    )
    audit_views = tuple(
        AuditView(
            action=event.action,
            actor=users.get(event.actor_id, "system") if event.actor_id else "system",
            occurred_at=event.occurred_at.isoformat(),
            entity_type=event.entity_type,
            reason=event.reason,
        )
        for event in events
    )
    approved = _approved(approval, facts, metrics, check_views, input_views)
    version = _deal_version(
        deal,
        approved,
        facts,
        metrics,
        check_views,
        input_views,
        exception_views,
        source_views,
        approval,
    )
    return WorkingSnapshot(
        deal_id=str(deal.id),
        issuer_name=deal.issuer_name,
        issue_type=deal.issue_type,
        reference_code=deal.reference_code,
        deal_version=version,
        policy_version=policy_version,
        approved=approved,
        facts=facts,
        metrics=metrics,
        checks=check_views,
        inputs=input_views,
        exceptions=exception_views,
        sources=source_views,
        audit=audit_views,
    )


def _fact(row: ExtractedField, documents: dict) -> FactView:
    document = documents.get(row.document_id)
    page = str(row.citation_page_number) if row.citation_page_number is not None else None
    if page is None and row.citation_section:
        page = row.citation_section
    return FactView(
        id=str(row.id),
        name=row.field_name,
        numeric=row.value_numeric,
        text=row.value_text,
        unit=row.unit,
        period=row.period,
        entity=row.entity_label,
        source_file=document.filename if document is not None else "not available",
        page=page or "not applicable",
        quote=row.citation_excerpt or "not applicable",
        confidence="not applicable" if row.confidence is None else format(row.confidence, "f"),
        validation_status=row.validation_status,
        created_at=row.created_at,
    )


def _approved(
    approval: Approval | None,
    facts: tuple[FactView, ...],
    metrics: tuple[MetricView, ...],
    checks: tuple[CheckView, ...],
    inputs: tuple[InputView, ...],
) -> bool:
    if approval is None or approval.decision != "approved" or approval.decided_at is None:
        return False
    stamps = [item.created_at for item in (*facts, *metrics, *checks, *inputs)]
    if not stamps:
        return True
    return approval.decided_at >= max(stamps)


def _deal_version(
    deal: Deal,
    approved: bool,
    facts: tuple[FactView, ...],
    metrics: tuple[MetricView, ...],
    checks: tuple[CheckView, ...],
    inputs: tuple[InputView, ...],
    exceptions: tuple[ExceptionView, ...],
    sources: tuple[SourceView, ...],
    approval: Approval | None,
) -> str:
    lines = [
        f"issuer|{deal.issuer_name}",
        f"issue|{deal.issue_type}",
        f"approved|{approved}",
        f"approval|{'' if approval is None else approval.id}|{'' if approval is None else approval.decision}",
    ]
    for fact in facts:
        lines.append(
            f"fact|{fact.id}|{fact.name}|{fact.period}|{fact.entity}|{fact.validation_status}|"
            f"{_num(fact.numeric)}|{fact.text}"
        )
    for metric in metrics:
        lines.append(
            f"metric|{metric.id}|{metric.formula_id}|{metric.period}|{metric.status}|{_num(metric.numeric)}"
        )
    for check in checks:
        lines.append(
            f"check|{check.id}|{check.rule_code}|{check.status}|{_num(check.actual_numeric)}|{check.reviewer_note}"
        )
    for item in inputs:
        lines.append(f"input|{item.id}|{item.name}|{_num(item.numeric)}|{item.text}")
    for item in exceptions:
        lines.append(f"exception|{item.id}|{item.kind}|{item.status}")
    for source in sources:
        lines.append(
            f"source|{source.id}|{source.sha256}|{source.is_current}|{source.captured_at}|{source.version}"
        )
    payload = "\n".join(lines).encode()
    return hashlib.sha256(payload).hexdigest()


def _num(value: Decimal | None) -> str:
    if value is None:
        return ""
    return format(value, "f")
