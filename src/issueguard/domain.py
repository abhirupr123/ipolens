"""Stable domain vocabulary for the IPO working pipeline.

The calculation and policy engines are later milestones. The names live here
now so rows written later use the same codes, and so an interview can point
at one place for the seven checks the problem statement requires.
"""

from dataclasses import dataclass

DOCUMENT_TYPES: tuple[str, ...] = (
    "rhp",
    "exchange_snapshot",
    "issuer_filing",
    "anchor",
    "policy",
    "public_snapshot",
    "exposure_summary",
    "template",
    "prior_note",
    "other",
)

# Previous notes are format references, not factual evidence. Templates are
# blank forms. "other" stays out of the fact base until someone classifies it.
NON_EVIDENCE_TYPES: frozenset[str] = frozenset({"template", "prior_note", "other"})

# Changeable market inputs must carry the time the snapshot was taken.
TIMESTAMP_REQUIRED_TYPES: frozenset[str] = frozenset({"exchange_snapshot", "public_snapshot"})

# Lower rank wins when two evidence documents disagree. Frozen onto the row
# at ingest so a later change to this table does not rewrite history.
# Order follows the problem statement: RHP, official exchange, issuer or
# lead-manager filing, anchor filing, investment policy, then public snapshots,
# then previous notes. The exposure summary is an internal limit input, not an
# issuer fact, so it sits with the policy rather than ahead of the RHP.
SOURCE_RANK: dict[str, int] = {
    "rhp": 1,
    "exchange_snapshot": 2,
    "issuer_filing": 3,
    "anchor": 4,
    "policy": 5,
    "exposure_summary": 6,
    "public_snapshot": 7,
    "prior_note": 8,
    "template": 9,
    "other": 10,
}

CONFIDENTIALITY_LEVELS: tuple[str, ...] = ("public", "internal", "confidential", "restricted")

ISSUE_TYPES: tuple[str, ...] = ("mainboard", "sme")

ROLES: tuple[str, ...] = ("admin", "analyst", "reviewer", "approver")

JOB_KINDS: tuple[str, ...] = (
    "parse_document",
    "extract_fields",
    "calculate",
    "evaluate_policy",
    "render_outputs",
)

# Only parse_document has a worker in this milestone. The other kinds are
# reserved so the queue does not need a migration when those stages land.
IMPLEMENTED_JOB_KINDS: frozenset[str] = frozenset({"parse_document"})


@dataclass(frozen=True, slots=True)
class PolicyRule:
    code: str
    clause: str
    threshold: str
    unit: str


# The seven mandatory Investment Policy checks from the problem statement.
# Nothing in this milestone evaluates them. They are named now so the policy
# table and the later engine share one code list.
MANDATORY_POLICY_CHECKS: tuple[PolicyRule, ...] = (
    PolicyRule(
        code="RATING_BBB_MINUS",
        clause="Minimum accepted rating is BBB- with a stable outlook.",
        threshold="BBB- stable",
        unit="rating",
    ),
    PolicyRule(
        code="POST_ISSUE_MCAP",
        clause="Post-issue market capitalisation at least INR 2,000 crore.",
        threshold="2000",
        unit="INR crore",
    ),
    PolicyRule(
        code="PROFITABILITY_3Y",
        clause="The issuer was profitable in each of the preceding three financial years.",
        threshold="3",
        unit="years",
    ),
    PolicyRule(
        code="FREE_FLOAT_10",
        clause="Post-issue free float at least 10 percent.",
        threshold="10",
        unit="percent",
    ),
    PolicyRule(
        code="BANK_HOLDING_1",
        clause="Bank holding stays below 1 percent of post-issue capital.",
        threshold="1",
        unit="percent",
    ),
    PolicyRule(
        code="GROUP_CONCENTRATION_50CR",
        clause="Industry or group allotment concentration capped at INR 50 crore.",
        threshold="50",
        unit="INR crore",
    ),
    PolicyRule(
        code="STOP_LOSS_5",
        clause="Stop-loss at 5 percent from the acquisition price.",
        threshold="5",
        unit="percent",
    ),
)
