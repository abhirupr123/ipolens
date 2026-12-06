"""Response shapes. Request bodies for JSON routes live next to the routes."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_serializer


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

    @computed_field
    @property
    def captured_at(self) -> datetime | None:
        return self.source_retrieved_at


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


def _decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


class FieldOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    document_id: uuid.UUID
    page_id: uuid.UUID | None
    field_name: str
    period: str | None
    entity_label: str | None
    value_text: str | None
    value_numeric: Decimal | None
    unit: str | None
    stated_scale: str | None
    canonical_unit: str | None
    schema_version: str | None
    extraction_method: str | None
    extractor: str
    llm_provider: str | None
    confidence: Decimal | None
    validation_status: str
    citation_page_number: int | None
    span_start: int | None
    span_end: int | None
    citation_excerpt: str | None
    citation_section: str | None
    is_current: bool
    supersedes_field_id: uuid.UUID | None
    correction_reason: str | None
    created_at: datetime

    @field_serializer("value_numeric", "confidence")
    def _serialize_decimal(self, value: Decimal | None) -> str | None:
        return _decimal(value)


class CalculationInputOut(BaseModel):
    field_id: uuid.UUID
    role: str


class CalculationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    metric: str
    formula_id: str
    formula_version: str
    formula: str
    engine_version: str
    result_numeric: Decimal | None
    result_text: str | None
    inputs: dict[str, Any]
    unit: str | None
    period: str | None
    exception_status: str
    blocked_reason: str | None
    is_current: bool
    created_at: datetime
    input_fields: list[CalculationInputOut] = Field(default_factory=list)

    @field_serializer("result_numeric")
    def _serialize_result(self, value: Decimal | None) -> str | None:
        return _decimal(value)


class ExceptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    kind: str
    severity: str
    status: str
    summary: str
    details: dict[str, Any]
    related_document_id: uuid.UUID | None
    related_field_id: uuid.UUID | None
    related_calculation_id: uuid.UUID | None
    created_at: datetime


class EnqueueOut(BaseModel):
    job: JobOut
    idempotent_replay: bool


class PolicyRuleOut(BaseModel):
    id: str
    title: str
    description: str
    metric: str
    comparator: str
    threshold: str
    unit: str
    outlook: str | None = None
    clause: str = ""
    clause_text: str = ""
    applicability: str = ""


class PolicyPackOut(BaseModel):
    code: str
    name: str
    version: str
    description: str
    evaluated: bool
    confirmed: bool
    rules: list[PolicyRuleOut]


class DealInputCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=80)
    scale: str = Field(default="unit", max_length=16)
    reason: str | None = Field(default=None, max_length=4000)


class DealInputOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    name: str
    value_numeric: Decimal | None
    value_text: str | None
    unit: str | None
    is_current: bool
    supersedes_id: uuid.UUID | None
    correction_reason: str | None
    created_at: datetime

    @field_serializer("value_numeric")
    def _serialize_value(self, value: Decimal | None) -> str | None:
        return _decimal(value)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class ResolveCreate(BaseModel):
    rationale: str = Field(min_length=1, max_length=4000)
    field_id: uuid.UUID | None = None


class CorrectionCreate(BaseModel):
    reason: str = Field(min_length=1, max_length=4000)
    value_numeric: str | None = Field(default=None, max_length=80)
    value_text: str | None = Field(default=None, max_length=4000)


class ApprovalCreate(BaseModel):
    decision: Literal["draft", "in_review", "approved", "rejected"]
    comment: str | None = Field(default=None, max_length=4000)


class NoteCreate(BaseModel):
    note: str = Field(min_length=1, max_length=4000)


class PolicyEvaluateCreate(BaseModel):
    policy_code: str = Field(default="sample_institutional", min_length=1, max_length=80)
    policy_version: str = Field(default="1", min_length=1, max_length=40)


class PolicyCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    rule_code: str
    policy_clause: str
    policy_version: str
    threshold_text: str
    actual_value_text: str | None
    actual_value_numeric: Decimal | None
    status: str
    reviewer_note: str | None
    comparator: str | None
    unit: str | None
    applicability: str | None
    input_lineage: dict[str, Any]
    reason: str | None
    details: dict[str, Any]
    is_current: bool
    created_at: datetime

    @field_serializer("actual_value_numeric")
    def _serialize_actual(self, value: Decimal | None) -> str | None:
        return _decimal(value)


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    decision: str
    is_current: bool
    approver_id: uuid.UUID | None
    comment: str | None
    decided_at: datetime | None
    created_at: datetime


class OutputOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deal_id: uuid.UUID
    kind: str
    version: int
    status: str
    template_code: str | None
    template_version: str | None
    policy_version: str | None
    deal_version: str | None
    content_type: str | None
    sha256: str | None
    byte_size: int | None
    created_at: datetime


class IcNoteSectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    output_artifact_id: uuid.UUID
    section_name: str
    verified_facts: list[Any]
    calculated_facts: list[Any]
    narrative: str
    sources: list[Any]
    reviewer_status: str
    narrative_origin: str
    created_at: datetime


class StageTimingOut(BaseModel):
    id: uuid.UUID
    stage: str
    attempt: int
    outcome: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int


class TimingReport(BaseModel):
    deal_id: uuid.UUID
    time_to_first_draft_ms: int | None
    stages: list[StageTimingOut]
