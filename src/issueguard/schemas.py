"""Response shapes. Request bodies for JSON routes live next to the routes."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None


class DealCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    issuer_name: str = Field(min_length=1, max_length=300)
    issue_type: Literal["mainboard", "sme"]
    confidentiality: Literal["public", "internal", "confidential", "restricted"] = "internal"
    reference_code: str | None = Field(default=None, max_length=80)


class DealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    issuer_name: str
    issue_type: str
    status: str
    confidentiality: str
    reference_code: str | None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    document_type: str
    filename: str
    content_type: str
    sha256: str
    version: int
    version_date: date | None
    is_current: bool
    usable_as_evidence: bool
    source_rank: int
    confidentiality: str
    source_owner: str | None
    source_retrieved_at: datetime | None
    storage_uri: str
    byte_size: int
    ingestion_status: str
    page_count: int | None
    created_at: datetime


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    document_id: uuid.UUID | None
    kind: str
    status: str
    attempt: int
    max_attempts: int
    run_after: datetime
    last_error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class IngestResponse(BaseModel):
    document: DocumentOut
    job: JobOut | None
    idempotent_replay: bool


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    page_number: int
    text: str
    extraction_method: str
    ocr_engine: str | None
    char_count: int
    image_count: int
    width: float | None
    height: float | None


class PageList(BaseModel):
    document_id: uuid.UUID
    pages: list[PageOut]


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seq: int
    occurred_at: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: uuid.UUID
    deal_id: uuid.UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    reason: str | None
    request_id: str | None


class AuditList(BaseModel):
    deal_id: uuid.UUID
    events: list[AuditEventOut]
