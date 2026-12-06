"""Mark an open exception superseded when a later pass no longer raises it.

Superseded is not a resolution. The row stays, `resolved_by` stays null, and
the audit log records the change. A person still resolves or waives. Nothing
here deletes an exception.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ipolens.audit import record_audit
from ipolens.field_schema import FIELD_SPECS, fact_key
from ipolens.models import ExceptionReport, ExtractedField

POLICY_EXCEPTION_KINDS: tuple[str, ...] = (
    "policy_breach",
    "unsupported_calculation",
    "low_confidence",
    "stale_market",
)
_SUPERSEDE_REASON = "A later evaluation no longer raises this exception."


def conflict_dedup(details: dict) -> str:
    stored = details.get("dedup_key")
    if isinstance(stored, str) and stored:
        return stored
    ids = ",".join(sorted(str(item) for item in details.get("candidate_ids") or []))
    return f"conflict:{details.get('field_key')}:{ids}"


def mark_superseded(
    session: Session,
    row: ExceptionReport,
    *,
    now: datetime,
    request_id: str | None,
) -> None:
    before_status = row.status
    row.status = "superseded"
    row.resolved_at = now
    row.resolved_by = None
    row.resolution_rationale = _SUPERSEDE_REASON
    record_audit(
        session,
        action="exception.superseded",
        entity_type="exception",
        entity_id=row.id,
        deal_id=row.deal_id,
        actor_type="system",
        before={"status": before_status},
        after={"status": "superseded", "kind": row.kind, "summary": row.summary},
        reason=_SUPERSEDE_REASON,
        request_id=request_id,
        occurred_at=now,
    )


def supersede_open(
    session: Session,
    *,
    deal_id: uuid.UUID,
    kinds: tuple[str, ...],
    live_keys: dict[str, set[str]],
    key_of,
    now: datetime,
    request_id: str | None,
) -> list[ExceptionReport]:
    """Supersede open rows of `kinds` whose key is absent from this pass."""
    rows = session.scalars(
        select(ExceptionReport).where(
            ExceptionReport.deal_id == deal_id,
            ExceptionReport.kind.in_(kinds),
            ExceptionReport.status == "open",
        )
    ).all()
    changed: list[ExceptionReport] = []
    for row in rows:
        if key_of(row) in live_keys.get(row.kind, set()):
            continue
        mark_superseded(session, row, now=now, request_id=request_id)
        changed.append(row)
    if changed:
        session.flush()
    return changed


def supersede_missing_fields(
    session: Session,
    *,
    deal_id: uuid.UUID,
    schema_version: str,
    now: datetime,
    request_id: str | None,
) -> list[ExceptionReport]:
    present = set(
        session.scalars(
            select(ExtractedField.field_name).where(
                ExtractedField.deal_id == deal_id,
                ExtractedField.schema_version == schema_version,
                ExtractedField.is_current.is_(True),
            )
        ).all()
    )
    live = {
        f"{schema_version}:{spec.name}" for spec in FIELD_SPECS if spec.required and spec.name not in present
    }

    def key_of(row: ExceptionReport) -> str:
        details = row.details or {}
        version = str(details.get("schema_version") or schema_version)
        return f"{version}:{details.get('field_name')}"

    return supersede_open(
        session,
        deal_id=deal_id,
        kinds=("missing_field",),
        live_keys={"missing_field": live},
        key_of=key_of,
        now=now,
        request_id=request_id,
    )


def supersede_conflicts(
    session: Session,
    *,
    deal_id: uuid.UUID,
    now: datetime,
    request_id: str | None,
) -> list[ExceptionReport]:
    rows = list(
        session.scalars(
            select(ExtractedField).where(
                ExtractedField.deal_id == deal_id,
                ExtractedField.is_current.is_(True),
                ExtractedField.validation_status == "conflict",
            )
        ).all()
    )
    grouped: dict[str, list[ExtractedField]] = {}
    for row in rows:
        grouped.setdefault(fact_key(row.field_name, row.period, row.entity_label), []).append(row)
    live: set[str] = set()
    for key, group in grouped.items():
        if len(group) < 2:
            continue
        ids = ",".join(sorted(str(item.id) for item in group))
        live.add(f"conflict:{key}:{ids}")
    return supersede_open(
        session,
        deal_id=deal_id,
        kinds=("conflict",),
        live_keys={"conflict": live},
        key_of=lambda row: conflict_dedup(row.details or {}),
        now=now,
        request_id=request_id,
    )


def supersede_policy_exceptions(
    session: Session,
    *,
    deal_id: uuid.UUID,
    live_keys: dict[str, set[str]],
    now: datetime,
    request_id: str | None,
) -> list[ExceptionReport]:
    covered = {kind: set(live_keys.get(kind, set())) for kind in POLICY_EXCEPTION_KINDS}

    def key_of(row: ExceptionReport) -> str:
        details = row.details or {}
        stored = details.get("dedup_key")
        return str(stored) if stored else ""

    return supersede_open(
        session,
        deal_id=deal_id,
        kinds=POLICY_EXCEPTION_KINDS,
        live_keys=covered,
        key_of=key_of,
        now=now,
        request_id=request_id,
    )
