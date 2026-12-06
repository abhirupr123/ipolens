"""Stage timings for a deal. Time to a first draft is derived from these rows."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ipolens.models import Job, StageTiming

STAGE_BY_KIND = {
    "parse_document": "ingest",
    "extract_fields": "extract",
    "calculate": "calc",
    "evaluate_policy": "policy",
    "render_outputs": "render",
}


def record_stage(session: Session, job: Job, *, outcome: str, finished_at: datetime) -> None:
    stage = STAGE_BY_KIND.get(job.kind)
    if stage is None or job.started_at is None:
        return
    if outcome not in {"succeeded", "failed", "retry_scheduled"}:
        return
    elapsed = finished_at - job.started_at
    duration_ms = max(0, int(elapsed.total_seconds() * 1000))
    session.add(
        StageTiming(
            deal_id=job.deal_id,
            job_id=job.id,
            stage=stage,
            attempt=job.attempt,
            outcome=outcome,
            started_at=job.started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
        )
    )


def timing_report(session: Session, deal_id: uuid.UUID) -> dict:
    rows = list(
        session.scalars(
            select(StageTiming).where(StageTiming.deal_id == deal_id).order_by(StageTiming.started_at)
        ).all()
    )
    ingest = [row.started_at for row in rows if row.stage == "ingest"]
    drafts = [row.finished_at for row in rows if row.stage == "render" and row.outcome == "succeeded"]
    draft_ms = None
    if ingest and drafts:
        draft_ms = max(0, int((min(drafts) - min(ingest)).total_seconds() * 1000))
    return {
        "deal_id": str(deal_id),
        "time_to_first_draft_ms": draft_ms,
        "stages": [
            {
                "id": str(row.id),
                "stage": row.stage,
                "attempt": row.attempt,
                "outcome": row.outcome,
                "started_at": row.started_at,
                "finished_at": row.finished_at,
                "duration_ms": row.duration_ms,
            }
            for row in rows
        ],
    }
