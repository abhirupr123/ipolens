"""Outputs, anchor page text, and superseded exceptions.

Revision ID: 0004_outputs
Revises: 0003_policy_review
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_outputs"
down_revision: str | None = "0003_policy_review"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.drop_constraint("ck_pages_method", "pages", type_="check")
    op.create_check_constraint(
        "ck_pages_method",
        "pages",
        "extraction_method IN ('pdf_text', 'ocr', 'no_text', 'tabular')",
    )
    op.drop_constraint("ck_exceptions_status", "exceptions", type_="check")
    op.drop_constraint("ck_exceptions_resolution", "exceptions", type_="check")
    op.create_check_constraint(
        "ck_exceptions_status",
        "exceptions",
        "status IN ('open', 'resolved', 'waived', 'superseded')",
    )
    op.create_check_constraint(
        "ck_exceptions_resolution",
        "exceptions",
        "(status = 'open' AND resolved_at IS NULL AND resolved_by IS NULL) OR "
        "(status = 'superseded' AND resolved_at IS NOT NULL AND resolved_by IS NULL "
        "AND resolution_rationale IS NOT NULL) OR "
        "(status IN ('resolved', 'waived') AND resolved_at IS NOT NULL "
        "AND resolved_by IS NOT NULL AND resolution_rationale IS NOT NULL)",
    )
    op.drop_constraint("ck_outputs_kind", "output_artifacts", type_="check")
    op.create_check_constraint(
        "ck_outputs_kind",
        "output_artifacts",
        "kind IN ('ipo_working', 'ic_note', 'ic_note_pdf', 'exception_report')",
    )
    op.add_column("output_artifacts", sa.Column("template_code", sa.String(80), nullable=True))
    op.add_column("output_artifacts", sa.Column("template_version", sa.String(40), nullable=True))
    op.add_column("output_artifacts", sa.Column("policy_version", sa.String(80), nullable=True))
    op.add_column("output_artifacts", sa.Column("deal_version", sa.String(64), nullable=True))
    op.add_column("output_artifacts", sa.Column("content_type", sa.String(120), nullable=True))
    op.add_column("output_artifacts", sa.Column("sha256", sa.String(64), nullable=True))
    op.add_column("output_artifacts", sa.Column("byte_size", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_outputs_byte_size",
        "output_artifacts",
        "byte_size IS NULL OR byte_size > 0",
    )
    op.create_check_constraint(
        "ck_outputs_sha256",
        "output_artifacts",
        "sha256 IS NULL OR sha256 ~ '^[a-f0-9]{64}$'",
    )
    op.create_check_constraint(
        "ck_outputs_deal_version",
        "output_artifacts",
        "deal_version IS NULL OR deal_version ~ '^[a-f0-9]{64}$'",
    )
    op.create_index(
        "uq_outputs_render_key",
        "output_artifacts",
        ["deal_id", "kind", "deal_version", "policy_version", "template_version"],
        unique=True,
        postgresql_where=sa.text("deal_version IS NOT NULL"),
    )
    op.create_table(
        "output_templates",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("version", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("document", JSONB, nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("code", "version", name="uq_output_templates_code_version"),
        sa.CheckConstraint("char_length(code) > 0", name="ck_output_templates_code"),
        sa.CheckConstraint("char_length(version) > 0", name="ck_output_templates_version"),
    )
    op.create_table(
        "ic_note_sections",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("output_artifact_id", UUID, sa.ForeignKey("output_artifacts.id"), nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("section_name", sa.String(120), nullable=False),
        sa.Column("verified_facts", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("calculated_facts", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("narrative", sa.Text(), nullable=False, server_default=""),
        sa.Column("sources", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="unreviewed"),
        sa.Column("narrative_origin", sa.String(16), nullable=False, server_default="none"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint(
            "output_artifact_id",
            "section_name",
            name="uq_ic_note_sections_output_name",
        ),
        sa.CheckConstraint("char_length(section_name) > 0", name="ck_ic_note_sections_name"),
        sa.CheckConstraint(
            "reviewer_status IN ('unreviewed', 'accepted', 'edited')",
            name="ck_ic_note_sections_status",
        ),
    )
    op.create_table(
        "stage_timings",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("finished_at", TS, nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "stage IN ('ingest', 'extract', 'calc', 'policy', 'render')",
            name="ck_stage_timings_stage",
        ),
        sa.CheckConstraint(
            "outcome IN ('succeeded', 'failed', 'retry_scheduled')",
            name="ck_stage_timings_outcome",
        ),
        sa.CheckConstraint("duration_ms >= 0", name="ck_stage_timings_duration"),
    )
    op.create_index("ix_stage_timings_deal", "stage_timings", ["deal_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_stage_timings_deal", table_name="stage_timings")
    op.drop_table("stage_timings")
    op.drop_table("ic_note_sections")
    op.drop_table("output_templates")
    op.drop_index("uq_outputs_render_key", table_name="output_artifacts")
    op.drop_constraint("ck_outputs_deal_version", "output_artifacts", type_="check")
    op.drop_constraint("ck_outputs_sha256", "output_artifacts", type_="check")
    op.drop_constraint("ck_outputs_byte_size", "output_artifacts", type_="check")
    op.drop_column("output_artifacts", "byte_size")
    op.drop_column("output_artifacts", "sha256")
    op.drop_column("output_artifacts", "content_type")
    op.drop_column("output_artifacts", "deal_version")
    op.drop_column("output_artifacts", "policy_version")
    op.drop_column("output_artifacts", "template_version")
    op.drop_column("output_artifacts", "template_code")
    op.execute("DELETE FROM output_artifacts WHERE kind = 'ic_note_pdf'")
    op.drop_constraint("ck_outputs_kind", "output_artifacts", type_="check")
    op.create_check_constraint(
        "ck_outputs_kind",
        "output_artifacts",
        "kind IN ('ipo_working', 'ic_note', 'exception_report')",
    )
    op.execute("DELETE FROM exceptions WHERE status = 'superseded'")
    op.drop_constraint("ck_exceptions_resolution", "exceptions", type_="check")
    op.drop_constraint("ck_exceptions_status", "exceptions", type_="check")
    op.create_check_constraint(
        "ck_exceptions_status",
        "exceptions",
        "status IN ('open', 'resolved', 'waived')",
    )
    op.create_check_constraint(
        "ck_exceptions_resolution",
        "exceptions",
        "(status = 'open' AND resolved_at IS NULL AND resolved_by IS NULL) OR "
        "(status IN ('resolved', 'waived') AND resolved_at IS NOT NULL "
        "AND resolved_by IS NOT NULL AND resolution_rationale IS NOT NULL)",
    )
    op.execute("UPDATE pages SET extraction_method = 'pdf_text' WHERE extraction_method = 'tabular'")
    op.drop_constraint("ck_pages_method", "pages", type_="check")
    op.create_check_constraint(
        "ck_pages_method",
        "pages",
        "extraction_method IN ('pdf_text', 'ocr', 'no_text')",
    )
