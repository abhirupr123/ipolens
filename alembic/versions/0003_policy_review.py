"""Policy evaluation, deal inputs, reviewer comments, and approval statuses.

Revision ID: 0003_policy_review
Revises: 0002_extraction
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_policy_review"
down_revision: str | None = "0002_extraction"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "policy_runs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("policy_pack_id", UUID, sa.ForeignKey("policy_packs.id"), nullable=True),
        sa.Column("job_id", UUID, sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("policy_code", sa.String(80), nullable=False),
        sa.Column("policy_version", sa.String(40), nullable=False),
        sa.Column("input_fingerprint", sa.String(64), nullable=False),
        sa.Column("overall_status", sa.String(32), nullable=False),
        sa.Column("overall_reason", sa.Text(), nullable=False),
        sa.Column("check_count", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint(
            "deal_id",
            "policy_code",
            "policy_version",
            "input_fingerprint",
            name="uq_policy_runs_snapshot",
        ),
        sa.CheckConstraint("input_fingerprint ~ '^[a-f0-9]{64}$'", name="ck_policy_runs_fingerprint"),
        sa.CheckConstraint(
            "overall_status IN ('pass', 'fail', 'conditional', 'manual_review', 'blocked')",
            name="ck_policy_runs_status",
        ),
        sa.CheckConstraint("check_count >= 0", name="ck_policy_runs_checks"),
        sa.CheckConstraint("char_length(policy_code) > 0", name="ck_policy_runs_code"),
        sa.CheckConstraint("char_length(policy_version) > 0", name="ck_policy_runs_version"),
    )
    op.add_column("policy_checks", sa.Column("policy_run_id", UUID, nullable=True))
    op.add_column("policy_checks", sa.Column("comparator", sa.String(40), nullable=True))
    op.add_column("policy_checks", sa.Column("unit", sa.String(40), nullable=True))
    op.add_column("policy_checks", sa.Column("applicability", sa.Text(), nullable=True))
    op.add_column("policy_checks", sa.Column("reason", sa.Text(), nullable=True))
    op.add_column(
        "policy_checks",
        sa.Column("input_lineage", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "policy_checks",
        sa.Column("details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "policy_checks",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_foreign_key(
        "fk_policy_checks_run",
        "policy_checks",
        "policy_runs",
        ["policy_run_id"],
        ["id"],
    )
    op.create_index("ix_policy_checks_deal_current", "policy_checks", ["deal_id", "is_current"])

    op.create_table(
        "deal_inputs",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("value_numeric", sa.Numeric(24, 6), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(40), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("supersedes_id", UUID, nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["supersedes_id"], ["deal_inputs.id"], name="fk_deal_inputs_supersedes"),
        sa.CheckConstraint("char_length(name) > 0", name="ck_deal_inputs_name"),
        sa.CheckConstraint(
            "value_text IS NOT NULL OR value_numeric IS NOT NULL",
            name="ck_deal_inputs_value",
        ),
    )
    op.create_index(
        "uq_deal_inputs_one_current",
        "deal_inputs",
        ["deal_id", "name"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_table(
        "exception_comments",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column("exception_id", UUID, sa.ForeignKey("exceptions.id"), nullable=False),
        sa.Column("deal_id", UUID, sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("author_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("char_length(body) > 0", name="ck_exception_comments_body"),
    )
    op.add_column(
        "approvals",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.drop_constraint("ck_approvals_decision", "approvals", type_="check")
    op.drop_constraint("ck_approvals_human", "approvals", type_="check")
    op.create_check_constraint(
        "ck_approvals_decision",
        "approvals",
        "decision IN ('draft', 'in_review', 'pending', 'approved', 'rejected')",
    )
    op.create_check_constraint(
        "ck_approvals_human",
        "approvals",
        "(decision IN ('draft', 'in_review', 'pending') AND approver_id IS NULL "
        "AND decided_at IS NULL) OR "
        "(decision IN ('approved', 'rejected') AND approver_id IS NOT NULL "
        "AND decided_at IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("UPDATE approvals SET decision = 'pending' WHERE decision IN ('draft', 'in_review')")
    op.drop_constraint("ck_approvals_human", "approvals", type_="check")
    op.drop_constraint("ck_approvals_decision", "approvals", type_="check")
    op.create_check_constraint(
        "ck_approvals_decision",
        "approvals",
        "decision IN ('pending', 'approved', 'rejected')",
    )
    op.create_check_constraint(
        "ck_approvals_human",
        "approvals",
        "(decision = 'pending' AND approver_id IS NULL AND decided_at IS NULL) OR "
        "(decision IN ('approved', 'rejected') AND approver_id IS NOT NULL "
        "AND decided_at IS NOT NULL)",
    )
    op.drop_column("approvals", "is_current")
    op.drop_table("exception_comments")
    op.drop_index("uq_deal_inputs_one_current", table_name="deal_inputs")
    op.drop_table("deal_inputs")
    op.drop_index("ix_policy_checks_deal_current", table_name="policy_checks")
    op.drop_constraint("fk_policy_checks_run", "policy_checks", type_="foreignkey")
    op.drop_column("policy_checks", "is_current")
    op.drop_column("policy_checks", "details")
    op.drop_column("policy_checks", "input_lineage")
    op.drop_column("policy_checks", "reason")
    op.drop_column("policy_checks", "applicability")
    op.drop_column("policy_checks", "unit")
    op.drop_column("policy_checks", "comparator")
    op.drop_column("policy_checks", "policy_run_id")
    op.drop_table("policy_runs")
