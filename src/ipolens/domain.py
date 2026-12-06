"""Stable domain vocabulary for the IPO working pipeline.

Policy rules are data in a policy pack, not constants named after an
institution. The sample pack lives next to this module. Evaluation is in
policy_engine.
"""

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
# Order: RHP, official exchange, issuer or lead-manager filing, anchor filing,
# investment policy, then public snapshots, then previous notes. The exposure
# summary is an internal limit input, not an issuer fact, so it sits with the
# policy rather than ahead of the RHP.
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

# render_outputs stays in the check constraint and fails closed.
# Policy evaluation is implemented. Excel and the IC note are not.
IMPLEMENTED_JOB_KINDS: frozenset[str] = frozenset(
    {"parse_document", "extract_fields", "calculate", "evaluate_policy"}
)

DEAL_INPUT_NAMES: tuple[str, ...] = (
    "proposed_allocation",
    "existing_group_exposure",
    "existing_industry_exposure",
    "allotment_price",
    "acquisition_price",
    "last_price",
    "issuer_limit",
    "issuer_used",
    "annual_limit",
    "annual_used",
    "exposure_limit",
    "exposure_used",
)

MONEY_INPUT_NAMES: frozenset[str] = frozenset(
    {
        "proposed_allocation",
        "existing_group_exposure",
        "existing_industry_exposure",
        "issuer_limit",
        "issuer_used",
        "annual_limit",
        "annual_used",
        "exposure_limit",
        "exposure_used",
    }
)

PRICE_INPUT_NAMES: frozenset[str] = frozenset({"allotment_price", "acquisition_price", "last_price"})


def hierarchy_names(raw: str | None = None) -> tuple[str, ...]:
    """Source order used when a conflict needs a suggestion. Lower index wins."""
    if raw is None or not raw.strip():
        return tuple(name for name, _rank in sorted(SOURCE_RANK.items(), key=lambda item: item[1]))
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    return names or hierarchy_names(None)


def rank_for(document_type: str, raw: str | None = None) -> int:
    names = hierarchy_names(raw)
    try:
        return names.index(document_type) + 1
    except ValueError:
        return len(names) + 1


def suggest_candidate(
    candidates: list[dict[str, object]], raw: str | None = None
) -> dict[str, object] | None:
    """The hierarchy's preferred source. The caller must not write that choice back."""
    if not candidates:
        return None
    order = hierarchy_names(raw)

    def sort_key(candidate: dict[str, object]) -> tuple[int, str]:
        document_type = str(candidate.get("document_type") or "")
        try:
            position = order.index(document_type)
        except ValueError:
            position = len(order)
        return position, str(candidate.get("field_id") or "")

    return min(candidates, key=sort_key)


# Offer documents and market snapshots can carry cited issuer facts.
# A policy pack, a template, a prior note, and an unclassified file cannot.
EXTRACTABLE_DOCUMENT_TYPES: frozenset[str] = frozenset(
    {
        "rhp",
        "exchange_snapshot",
        "issuer_filing",
        "anchor",
        "public_snapshot",
    }
)
