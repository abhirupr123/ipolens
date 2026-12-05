"""Initial schema for the IPO-working pipeline.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("api_key_hash", sa.String(64), nullable=False),
        sa.Column("api_key_prefix", sa.String(16), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("api_key_hash", name="uq_users_api_key_hash"),
        sa.CheckConstraint(
            "role IN ('admin', 'analyst', 'reviewer', 'approver')",
            name="ck_users_role",
        ),
    )
    op.create_table(
        "deals",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("issuer_name", sa.String(300), nullable=False),
        sa.Column("issue_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("confidentiality", sa.String(32), nullable=False),
        sa.Column("reference_code", sa.String(80), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("issue_type IN ('mainboard', 'sme')", name="ck_deals_issue_type"),
        sa.CheckConstraint("status IN ('open', 'in_review', 'closed')", name="ck_deals_status"),
        sa.CheckConstraint(
            "confidentiality IN ('public', 'internal', 'confidential', 'restricted')",
            name="ck_deals_confidentiality",
        ),
    )
    op.create_table(
        "documents",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("document_type", sa.String(40), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("version_date", sa.Date, nullable=True),
        sa.Column("is_current", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("usable_as_evidence", sa.Boolean, nullable=False),
        sa.Column("source_rank", sa.Integer, nullable=False),
        sa.Column("confidentiality", sa.String(32), nullable=False),
        sa.Column("source_owner", sa.String(200), nullable=True),
        sa.Column("source_retrieved_at", TS, nullable=True),
        sa.Column("storage_key", sa.String(64), nullable=False),
        sa.Column("storage_uri", sa.String(500), nullable=False),
        sa.Column("byte_size", sa.Integer, nullable=False),
        sa.Column("ingestion_status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column("superseded_by", UUID, nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["superseded_by"], ["documents.id"], name="fk_documents_superseded_by"),
        sa.UniqueConstraint("deal_id", "sha256", name="uq_documents_deal_sha256"),
        sa.UniqueConstraint("deal_id", "document_type", "version", name="uq_documents_deal_type_version"),
        sa.CheckConstraint("version >= 1", name="ck_documents_version"),
        sa.CheckConstraint("byte_size > 0", name="ck_documents_byte_size"),
        sa.CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="ck_documents_sha256"),
        sa.CheckConstraint("storage_key ~ '^[a-f0-9]{64}$'", name="ck_documents_storage_key"),
        sa.CheckConstraint(
            "document_type IN ('rhp', 'exchange_snapshot', 'issuer_filing', 'anchor', "
            "'policy', 'public_snapshot', 'exposure_summary', 'template', 'prior_note', 'other')",
            name="ck_documents_type",
        ),
        sa.CheckConstraint(
            "confidentiality IN ('public', 'internal', 'confidential', 'restricted')",
            name="ck_documents_confidentiality",
        ),
        sa.CheckConstraint(
            "ingestion_status IN ('queued', 'parsing', 'parsed', 'failed')",
            name="ck_documents_ingestion_status",
        ),
        sa.CheckConstraint(
            "document_type NOT IN ('exchange_snapshot', 'public_snapshot') "
            "OR source_retrieved_at IS NOT NULL",
            name="ck_documents_snapshot_timestamp",
        ),
        sa.CheckConstraint(
            "document_type NOT IN ('template', 'prior_note', 'other') OR usable_as_evidence = false",
            name="ck_documents_non_evidence",
        ),
        sa.CheckConstraint("page_count IS NULL OR page_count >= 0", name="ck_documents_page_count"),
        sa.CheckConstraint("source_rank >= 1", name="ck_documents_source_rank"),
    )
    op.create_index(
        "uq_documents_one_current",
        "documents",
        ["deal_id", "document_type"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_table(
        "pages",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("document_id", UUID, sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("page_number", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("extraction_method", sa.String(16), nullable=False),
        sa.Column("ocr_engine", sa.String(32), nullable=True),
        sa.Column("char_count", sa.Integer, nullable=False),
        sa.Column("image_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("width", sa.Numeric(10, 2), nullable=True),
        sa.Column("height", sa.Numeric(10, 2), nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("document_id", "page_number", name="uq_pages_document_page"),
        sa.CheckConstraint("page_number >= 1", name="ck_pages_number"),
        sa.CheckConstraint("char_count >= 0", name="ck_pages_char_count"),
        sa.CheckConstraint("image_count >= 0", name="ck_pages_image_count"),
        sa.CheckConstraint(
            "extraction_method IN ('pdf_text', 'ocr', 'no_text')",
            name="ck_pages_method",
        ),
    )
    op.create_table(
        "jobs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("document_id", UUID, sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("payload", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer, nullable=False),
        sa.Column("run_after", TS, nullable=False, server_default=sa.text("now()")),
        sa.Column("locked_at", TS, nullable=True),
        sa.Column("locked_by", sa.String(200), nullable=True),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("enqueued_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "kind IN ('parse_document', 'extract_fields', 'calculate', 'evaluate_policy', 'render_outputs')",
            name="ck_jobs_kind",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_jobs_status",
        ),
        sa.CheckConstraint("attempt >= 0", name="ck_jobs_attempt"),
        sa.CheckConstraint("max_attempts >= 1", name="ck_jobs_max_attempts"),
        sa.CheckConstraint(
            "kind <> 'parse_document' OR document_id IS NOT NULL",
            name="ck_jobs_parse_has_document",
        ),
    )
    op.create_index("ix_jobs_document_id", "jobs", ["document_id"])
    op.create_index(
        "ix_jobs_claimable",
        "jobs",
        ["run_after", "created_at"],
        postgresql_where=sa.text("status = 'queued'"),
    )
    op.create_table(
        "extracted_fields",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("document_id", UUID, sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("page_id", UUID, sa.ForeignKey("pages.id"), nullable=True),
        sa.Column("field_name", sa.String(120), nullable=False),
        sa.Column("value_text", sa.Text, nullable=True),
        sa.Column("value_numeric", sa.Numeric(24, 6), nullable=True),
        sa.Column("unit", sa.String(40), nullable=True),
        sa.Column("period", sa.String(40), nullable=True),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column("validation_status", sa.String(32), nullable=False, server_default="unvalidated"),
        sa.Column("citation_page_number", sa.Integer, nullable=True),
        sa.Column("citation_section", sa.String(200), nullable=True),
        sa.Column("citation_bbox", JSONB, nullable=True),
        sa.Column("span_start", sa.Integer, nullable=True),
        sa.Column("span_end", sa.Integer, nullable=True),
        sa.Column("citation_excerpt", sa.Text, nullable=True),
        sa.Column("extractor", sa.String(16), nullable=False),
        sa.Column("llm_provider", sa.String(32), nullable=True),
        sa.Column("is_current", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("supersedes_field_id", UUID, nullable=True),
        sa.Column("correction_reason", sa.Text, nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(
            ["supersedes_field_id"], ["extracted_fields.id"], name="fk_fields_supersedes"
        ),
        sa.CheckConstraint(
            "validation_status IN ('unvalidated', 'valid', 'invalid', 'missing', 'conflict')",
            name="ck_fields_validation",
        ),
        sa.CheckConstraint("extractor IN ('llm', 'human', 'rule')", name="ck_fields_extractor"),
        sa.CheckConstraint(
            "value_text IS NOT NULL OR value_numeric IS NOT NULL",
            name="ck_fields_has_value",
        ),
        sa.CheckConstraint(
            "page_id IS NOT NULL OR citation_section IS NOT NULL",
            name="ck_fields_citation",
        ),
        sa.CheckConstraint(
            "page_id IS NULL OR citation_page_number IS NOT NULL",
            name="ck_fields_page_number",
        ),
        sa.CheckConstraint(
            "span_start IS NULL OR span_end IS NULL OR span_end >= span_start",
            name="ck_fields_span",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_fields_confidence",
        ),
        sa.CheckConstraint("char_length(field_name) > 0", name="ck_fields_name"),
    )
    op.create_table(
        "calculations",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("metric", sa.String(120), nullable=False),
        sa.Column("result_numeric", sa.Numeric(24, 6), nullable=True),
        sa.Column("result_text", sa.Text, nullable=True),
        sa.Column("formula", sa.Text, nullable=False),
        sa.Column("inputs", JSONB, nullable=False),
        sa.Column("unit", sa.String(40), nullable=True),
        sa.Column("period", sa.String(40), nullable=True),
        sa.Column("exception_status", sa.String(40), nullable=False),
        sa.Column("engine_version", sa.String(40), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "exception_status IN ('none', 'division_by_zero', 'negative_denominator', "
            "'non_comparable_period', 'missing_input')",
            name="ck_calculations_exception",
        ),
        sa.CheckConstraint(
            "(exception_status = 'none' AND result_numeric IS NOT NULL) OR exception_status <> 'none'",
            name="ck_calculations_result",
        ),
    )
    op.create_table(
        "policy_checks",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("rule_code", sa.String(80), nullable=False),
        sa.Column("policy_clause", sa.Text, nullable=False),
        sa.Column("policy_version", sa.String(40), nullable=False),
        sa.Column("threshold_text", sa.Text, nullable=False),
        sa.Column("actual_value_text", sa.Text, nullable=True),
        sa.Column("actual_value_numeric", sa.Numeric(24, 6), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("reviewer_note", sa.Text, nullable=True),
        sa.Column("reviewer_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "status IN ('pass', 'fail', 'conditional', 'manual_review', 'blocked')",
            name="ck_policy_status",
        ),
    )
    op.create_table(
        "exceptions",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("related_document_id", UUID, sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("related_field_id", UUID, sa.ForeignKey("extracted_fields.id"), nullable=True),
        sa.Column("related_policy_check_id", UUID, sa.ForeignKey("policy_checks.id"), nullable=True),
        sa.Column("related_calculation_id", UUID, sa.ForeignKey("calculations.id"), nullable=True),
        sa.Column("resolution_value", sa.Text, nullable=True),
        sa.Column("resolution_rationale", sa.Text, nullable=True),
        sa.Column("resolved_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "kind IN ('missing_field', 'conflict', 'stale_market', "
            "'unsupported_calculation', 'low_confidence', 'policy_breach')",
            name="ck_exceptions_kind",
        ),
        sa.CheckConstraint("severity IN ('critical', 'non_critical')", name="ck_exceptions_severity"),
        sa.CheckConstraint("status IN ('open', 'resolved', 'waived')", name="ck_exceptions_status"),
        sa.CheckConstraint(
            "(status = 'open' AND resolved_at IS NULL AND resolved_by IS NULL) OR "
            "(status IN ('resolved', 'waived') AND resolved_at IS NOT NULL "
            "AND resolved_by IS NOT NULL AND resolution_rationale IS NOT NULL)",
            name="ck_exceptions_resolution",
        ),
    )
    op.create_table(
        "output_artifacts",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("storage_uri", sa.String(500), nullable=True),
        sa.Column("storage_key", sa.String(64), nullable=True),
        sa.Column("content_labels", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("supersedes_id", UUID, nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["supersedes_id"], ["output_artifacts.id"], name="fk_outputs_supersedes"),
        sa.UniqueConstraint("deal_id", "kind", "version", name="uq_outputs_deal_kind_version"),
        sa.CheckConstraint(
            "kind IN ('ipo_working', 'ic_note', 'exception_report')",
            name="ck_outputs_kind",
        ),
        sa.CheckConstraint("status IN ('draft', 'current', 'superseded')", name="ck_outputs_status"),
        sa.CheckConstraint("version >= 1", name="ck_outputs_version"),
    )
    op.create_table(
        "approvals",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("output_artifact_id", UUID, sa.ForeignKey("output_artifacts.id"), nullable=True),
        sa.Column("decision", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("approver_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("decided_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "decision IN ('pending', 'approved', 'rejected')",
            name="ck_approvals_decision",
        ),
        sa.CheckConstraint(
            "(decision = 'pending' AND approver_id IS NULL AND decided_at IS NULL) OR "
            "(decision IN ('approved', 'rejected') AND approver_id IS NOT NULL "
            "AND decided_at IS NOT NULL)",
            name="ck_approvals_human",
        ),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("seq", sa.BigInteger, sa.Identity(), nullable=False),
        sa.Column("occurred_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.Column("actor_type", sa.String(16), nullable=False),
        sa.Column("actor_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_role", sa.String(32), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", UUID, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=True),
        sa.Column("before", JSONB, nullable=True),
        sa.Column("after", JSONB, nullable=True),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.CheckConstraint("actor_type IN ('user', 'system')", name="ck_audit_actor_type"),
        sa.CheckConstraint(
            "(actor_type = 'system' AND actor_id IS NULL) OR (actor_type = 'user' AND actor_id IS NOT NULL)",
            name="ck_audit_actor",
        ),
        sa.CheckConstraint("char_length(action) > 0", name="ck_audit_action"),
        sa.CheckConstraint("char_length(entity_type) > 0", name="ck_audit_entity_type"),
        comment="Append-only. A trigger rejects UPDATE and DELETE.",
    )
    op.create_index("uq_audit_seq", "audit_events", ["seq"], unique=True)
    op.create_index("ix_audit_deal_seq", "audit_events", ["deal_id", "seq"])
    op.create_index("ix_audit_entity", "audit_events", ["entity_type", "entity_id"])
    op.execute(
        """
        CREATE FUNCTION audit_events_immutable() RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only (action %)', TG_OP;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_events_no_mutation
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW
        EXECUTE FUNCTION audit_events_immutable();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_mutation ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS audit_events_immutable()")
    for name in (
        "audit_events",
        "approvals",
        "output_artifacts",
        "exceptions",
        "policy_checks",
        "calculations",
        "extracted_fields",
        "jobs",
        "pages",
        "documents",
        "deals",
        "users",
    ):
        op.drop_table(name)
