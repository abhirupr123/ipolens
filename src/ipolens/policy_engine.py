"""Evaluate a policy pack against cited inputs. Decimal only. No database.

A check is pass, fail, conditional, or manual_review. Missing, unverified,
conflicting, and low-confidence inputs are manual_review. The engine does not
treat uncertain data as a pass. An unknown or unconfirmed pack version does
not produce those four statuses: every check is blocked, and the overall
conclusion is blocked.

The seven sample rules and the headroom rules read thresholds from the pack.
The rule id does not contain the threshold.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from ipolens.money import quantize
from ipolens.policies import PolicyPackDef, PolicyRuleDef

CRORE = Decimal("10000000")
PACK_BLOCK_REASON = "policy pack version is unknown or unconfirmed"

# Long-term rating order used by the sample pack. Higher ranks are stronger.
RATING_SCALE: tuple[str, ...] = (
    "D",
    "C",
    "B-",
    "B",
    "B+",
    "BB-",
    "BB",
    "BB+",
    "BBB-",
    "BBB",
    "BBB+",
    "A-",
    "A",
    "A+",
    "AA-",
    "AA",
    "AA+",
    "AAA",
)
_RATING_RANK = {token: index for index, token in enumerate(RATING_SCALE)}

MANDATORY_RULES = (
    "RATING_FLOOR",
    "POST_ISSUE_MCAP_MIN",
    "PROFITABILITY_YEARS",
    "FREE_FLOAT_MIN_PCT",
    "HOLDING_LIMIT_PCT",
    "GROUP_CONCENTRATION_MAX",
    "STOP_LOSS_PCT",
)


@dataclass(frozen=True, slots=True)
class PolicyInput:
    name: str
    status: str
    numeric: Decimal | None = None
    text: str | None = None
    input_id: str | None = None
    input_ids: tuple[str, ...] = ()
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CheckResult:
    rule_id: str
    policy_clause: str
    clause: str
    threshold_text: str
    operator: str
    unit: str
    applicability: str
    metric: str
    status: str
    actual_numeric: Decimal | None
    actual_text: str | None
    reason: str | None
    input_ids: tuple[str, ...]
    lineage: tuple[dict[str, str | None], ...]
    details: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Evaluation:
    overall_status: str
    overall_reason: str
    checks: tuple[CheckResult, ...]
    pack_code: str
    pack_version: str


def evaluate(
    pack: PolicyPackDef,
    inputs: dict[str, PolicyInput],
    *,
    known: bool,
    confirmed: bool,
) -> Evaluation:
    if not known or not confirmed:
        checks = tuple(_blocked_check(rule) for rule in pack.rules)
        return Evaluation(
            overall_status="blocked",
            overall_reason=PACK_BLOCK_REASON,
            checks=checks,
            pack_code=pack.code,
            pack_version=pack.version,
        )
    checks: list[CheckResult] = []
    for rule in pack.rules:
        result = evaluate_rule(rule, inputs)
        if result is not None:
            checks.append(result)
    status, reason = _overall(checks)
    return Evaluation(
        overall_status=status,
        overall_reason=reason,
        checks=tuple(checks),
        pack_code=pack.code,
        pack_version=pack.version,
    )


def evaluate_rule(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult | None:
    if rule.id == "RATING_FLOOR" or rule.comparator == "rating_at_least":
        return _rating(rule, inputs)
    if rule.id == "POST_ISSUE_MCAP_MIN":
        return _mcap(rule, inputs)
    if rule.id == "PROFITABILITY_YEARS" or rule.comparator == "min_positive_years":
        return _profitability(rule, inputs)
    if rule.id == "FREE_FLOAT_MIN_PCT":
        return _free_float(rule, inputs)
    if rule.id == "HOLDING_LIMIT_PCT":
        return _holding(rule, inputs)
    if rule.id == "GROUP_CONCENTRATION_MAX":
        return _concentration(rule, inputs)
    if rule.id == "STOP_LOSS_PCT":
        return _stop_loss(rule, inputs)
    if rule.comparator == "headroom":
        return _headroom(rule, inputs)
    return _generic(rule, inputs)


def rating_rank(token: str) -> int | None:
    return _RATING_RANK.get(token.upper())


def parse_rating(text: str | None) -> tuple[str | None, str]:
    """Return the rating token and an outlook class: stable, watch, directional, missing."""
    if not text or not text.strip():
        return None, "missing"
    tokens = sorted(_RATING_RANK, key=len, reverse=True)
    found: str | None = None
    upper = text.upper()
    for token in tokens:
        if token in upper:
            found = token
            break
    lowered = text.lower()
    if "watch" in lowered:
        outlook = "watch"
    elif "stable" in lowered:
        outlook = "stable"
    elif "positive" in lowered or "negative" in lowered:
        outlook = "directional"
    else:
        outlook = "missing"
    return found, outlook


def _overall(checks: list[CheckResult]) -> tuple[str, str]:
    statuses = {item.status for item in checks}
    if "blocked" in statuses:
        return "blocked", PACK_BLOCK_REASON
    if "manual_review" in statuses:
        return "manual_review", "one or more checks need a person"
    if "fail" in statuses:
        return "fail", "one or more checks failed a threshold"
    if "conditional" in statuses:
        return "conditional", "one or more checks are conditional"
    if checks and statuses == {"pass"}:
        return "pass", "every evaluated check passed"
    return "manual_review", "the pack produced no check to conclude from"


def _blocked_check(rule: PolicyRuleDef) -> CheckResult:
    return _result(
        rule,
        status="blocked",
        reason=PACK_BLOCK_REASON,
        actual_text=None,
        consulted=(),
    )


def _rating(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    item = inputs.get("credit_rating")
    uncertain = _uncertain((item,) if item is not None else ())
    if item is None or uncertain is not None:
        reason, ids = uncertain or ("missing input: credit_rating", ())
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=_text(item),
            consulted=_present(item),
            input_ids=ids,
        )
    token, outlook = parse_rating(item.text)
    floor = rating_rank(rule.threshold)
    actual = rating_rank(token) if token else None
    if token is None or floor is None or actual is None:
        return _result(
            rule,
            status="manual_review",
            reason="credit rating could not be read on the rating scale",
            actual_text=item.text,
            consulted=(item,),
        )
    meets = actual >= floor
    if not meets:
        return _result(
            rule,
            status="fail",
            reason=f"{token} is below {rule.threshold}",
            actual_text=item.text,
            consulted=(item,),
        )
    if outlook == "stable":
        return _result(
            rule,
            status="pass",
            reason=None,
            actual_text=item.text,
            consulted=(item,),
        )
    if outlook in {"watch", "directional"}:
        return _result(
            rule,
            status="conditional",
            reason="rating meets the floor but the outlook is not stable",
            actual_text=item.text,
            consulted=(item,),
        )
    return _result(
        rule,
        status="manual_review",
        reason="outlook was not stated",
        actual_text=item.text,
        consulted=(item,),
    )


def _mcap(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    lower = inputs.get("post_issue_mcap_lower")
    upper = inputs.get("post_issue_mcap_upper")
    problem = _named_gap((("post_issue_mcap_lower", lower), ("post_issue_mcap_upper", upper)))
    missing_end = lower is None or upper is None or lower.numeric is None or upper.numeric is None
    if problem is not None or missing_end:
        reason, ids = problem or ("missing input: post-issue market capitalisation", ())
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=_pair_text(lower, upper),
            consulted=_present(lower, upper),
            input_ids=ids,
        )
    assert lower.numeric is not None and upper.numeric is not None
    floor = _money_threshold(rule)
    lower_ok = lower.numeric >= floor
    upper_ok = upper.numeric >= floor
    text = _pair_text(lower, upper)
    if lower_ok and upper_ok:
        return _result(
            rule,
            status="pass",
            reason=None,
            actual_numeric=lower.numeric,
            actual_text=text,
            consulted=(lower, upper),
        )
    if lower_ok or upper_ok:
        return _result(
            rule,
            status="conditional",
            reason="only one end of the price band meets the market-cap floor",
            actual_numeric=lower.numeric,
            actual_text=text,
            consulted=(lower, upper),
        )
    return _result(
        rule,
        status="fail",
        reason="neither end of the price band meets the market-cap floor",
        actual_numeric=lower.numeric,
        actual_text=text,
        consulted=(lower, upper),
    )


def _profitability(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    count = int(rule.threshold)
    years = _pat_years(inputs)
    if not years:
        return _result(
            rule,
            status="manual_review",
            reason="missing input: pat",
            actual_text=None,
            consulted=(),
        )
    latest = max(int(period[2:]) for period, _item in years)
    window = [f"FY{year}" for year in range(latest - count + 1, latest + 1)]
    by_period = {period: item for period, item in years}
    consulted: list[PolicyInput] = []
    missing: list[str] = []
    for period in window:
        item = by_period.get(period)
        if item is None:
            missing.append(period)
            continue
        consulted.append(item)
    if missing:
        return _result(
            rule,
            status="manual_review",
            reason="missing input: " + ", ".join(f"pat:{period}" for period in missing),
            actual_text=_pat_text(consulted),
            consulted=tuple(consulted),
        )
    problem = _uncertain(tuple(consulted))
    if problem is not None:
        reason, ids = problem
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=_pat_text(consulted),
            consulted=tuple(consulted),
            input_ids=ids,
        )
    values = [item.numeric for item in consulted]
    assert all(value is not None for value in values)
    numbers = [value for value in values if value is not None]
    if any(value < 0 for value in numbers):
        return _result(
            rule,
            status="fail",
            reason="profit after tax was not positive in each of the preceding years",
            actual_text=_pat_text(consulted),
            consulted=tuple(consulted),
        )
    if any(value == 0 for value in numbers):
        return _result(
            rule,
            status="conditional",
            reason="a preceding year broke even, so profit after tax was not positive in each year",
            actual_text=_pat_text(consulted),
            consulted=tuple(consulted),
        )
    return _result(
        rule,
        status="pass",
        reason=None,
        actual_text=_pat_text(consulted),
        consulted=tuple(consulted),
    )


def _free_float(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    calculated = inputs.get("post_issue_free_float_pct")
    printed = inputs.get("promoter_post_issue_pct")
    problem = _named_gap((("post_issue_free_float_pct", calculated),))
    if printed is not None and printed.status not in {"usable", "missing"}:
        printed_problem = _uncertain((printed,))
        problem = printed_problem or problem
    if calculated is None or problem is not None or calculated.numeric is None:
        reason, ids = problem or ("missing input: post_issue_free_float_pct", ())
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=_fmt(calculated.numeric) if calculated is not None else None,
            consulted=_present(calculated, printed),
            input_ids=ids,
        )
    floor = Decimal(rule.threshold)
    calc_ok = calculated.numeric >= floor
    implied: Decimal | None = None
    if printed is not None and printed.status == "usable" and printed.numeric is not None:
        implied = Decimal(100) - printed.numeric
    if implied is None:
        status = "pass" if calc_ok else "fail"
        reason = None if calc_ok else "post-issue free float is below the floor"
        return _result(
            rule,
            status=status,
            reason=reason,
            actual_numeric=calculated.numeric,
            actual_text=_fmt(calculated.numeric),
            consulted=_present(calculated),
        )
    implied_ok = implied >= floor
    text = f"calculated {_fmt(calculated.numeric)}; implied public {_fmt(implied)}"
    if calc_ok and implied_ok:
        return _result(
            rule,
            status="pass",
            reason=None,
            actual_numeric=calculated.numeric,
            actual_text=text,
            consulted=(calculated, printed),  # type: ignore[arg-type]
        )
    if not calc_ok and not implied_ok:
        return _result(
            rule,
            status="fail",
            reason="post-issue free float is below the floor",
            actual_numeric=calculated.numeric,
            actual_text=text,
            consulted=(calculated, printed),  # type: ignore[arg-type]
        )
    return _result(
        rule,
        status="conditional",
        reason="the share-count free float and the printed promoter holding do not agree on the floor",
        actual_numeric=calculated.numeric,
        actual_text=text,
        consulted=(calculated, printed),  # type: ignore[arg-type]
    )


def _holding(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    proposed = inputs.get("proposed_allocation")
    lower = inputs.get("post_issue_mcap_lower")
    upper = inputs.get("post_issue_mcap_upper")
    problem = _named_gap(
        (
            ("proposed_allocation", proposed),
            ("post_issue_mcap_lower", lower),
            ("post_issue_mcap_upper", upper),
        )
    )
    if (
        problem is not None
        or proposed is None
        or lower is None
        or upper is None
        or proposed.numeric is None
        or lower.numeric is None
        or upper.numeric is None
    ):
        reason, ids = problem or ("missing input: proposed_allocation", ())
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=None,
            consulted=_present(proposed, lower, upper),
            input_ids=ids,
        )
    assert proposed.numeric is not None and lower.numeric is not None and upper.numeric is not None
    ends = (("lower", lower.numeric), ("upper", upper.numeric))
    for _label, capital in ends:
        bad = _bad_divisor(capital)
        if bad is not None:
            return _result(
                rule,
                status="manual_review",
                reason=bad,
                actual_text=None,
                consulted=(proposed, lower, upper),
            )
    floor = Decimal(rule.threshold)
    percents = [(label, proposed.numeric / capital * Decimal(100)) for label, capital in ends]
    flags = [(label, percent < floor) for label, percent in percents]
    text = ", ".join(f"{label} {_fmt(quantize(percent))}" for label, percent in percents)
    details = {f"holding_pct_{label}": _fmt(quantize(percent)) or "" for label, percent in percents}
    if all(ok for _label, ok in flags):
        return _result(
            rule,
            status="pass",
            reason=None,
            actual_numeric=quantize(percents[0][1]),
            actual_text=text,
            consulted=(proposed, lower, upper),
            details=details,
        )
    if any(ok for _label, ok in flags):
        return _result(
            rule,
            status="conditional",
            reason="the holding is below the limit at only one end of the price band",
            actual_numeric=quantize(percents[0][1]),
            actual_text=text,
            consulted=(proposed, lower, upper),
            details=details,
        )
    return _result(
        rule,
        status="fail",
        reason="the holding is not below the limit",
        actual_numeric=quantize(percents[0][1]),
        actual_text=text,
        consulted=(proposed, lower, upper),
        details=details,
    )


def _concentration(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    proposed = inputs.get("proposed_allocation")
    group = inputs.get("existing_group_exposure")
    industry = inputs.get("existing_industry_exposure")
    if proposed is None or _uncertain((proposed,)) is not None:
        reason, ids = _uncertain((proposed,) if proposed is not None else ()) or (
            "missing input: proposed_allocation",
            (),
        )
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=None,
            consulted=_present(proposed, group, industry),
            input_ids=ids,
        )
    group_known = group is not None and group.status != "missing"
    industry_known = industry is not None and industry.status != "missing"
    if not group_known and not industry_known:
        return _result(
            rule,
            status="manual_review",
            reason="missing input: existing exposure",
            actual_text=None,
            consulted=_present(proposed),
        )
    uncertain_parts = [item for item in (group, industry) if item is not None and item.status != "missing"]
    problem = _uncertain(tuple(uncertain_parts))
    if problem is not None:
        reason, ids = problem
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=None,
            consulted=_present(proposed, group, industry),
            input_ids=ids,
        )
    assert proposed.numeric is not None
    floor = _money_threshold(rule)
    totals: list[tuple[str, Decimal]] = []
    consulted: list[PolicyInput] = [proposed]
    if group_known and group is not None and group.numeric is not None:
        totals.append(("group", proposed.numeric + group.numeric))
        consulted.append(group)
    if industry_known and industry is not None and industry.numeric is not None:
        totals.append(("industry", proposed.numeric + industry.numeric))
        consulted.append(industry)
    if not totals:
        return _result(
            rule,
            status="manual_review",
            reason="missing input: existing exposure",
            actual_text=None,
            consulted=tuple(consulted),
        )
    flags = [(label, total <= floor) for label, total in totals]
    text = ", ".join(f"{label} {_crore(total)} crore" for label, total in totals)
    details = {f"{label}_total_crore": _crore(total) for label, total in totals}
    if all(ok for _label, ok in flags) and len(flags) == 2:
        return _result(
            rule,
            status="pass",
            reason=None,
            actual_numeric=totals[0][1],
            actual_text=text,
            consulted=tuple(consulted),
            details=details,
        )
    if all(ok for _label, ok in flags):
        return _result(
            rule,
            status="conditional",
            reason="only one of group and industry exposure was available",
            actual_numeric=totals[0][1],
            actual_text=text,
            consulted=tuple(consulted),
            details=details,
        )
    if any(ok for _label, ok in flags):
        return _result(
            rule,
            status="conditional",
            reason="group and industry exposure do not agree on the cap",
            actual_numeric=totals[0][1],
            actual_text=text,
            consulted=tuple(consulted),
            details=details,
        )
    return _result(
        rule,
        status="fail",
        reason="proposed allocation plus existing exposure exceeds the cap",
        actual_numeric=totals[0][1],
        actual_text=text,
        consulted=tuple(consulted),
        details=details,
    )


def _stop_loss(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    allotment = inputs.get("allotment_price")
    acquisition = inputs.get("acquisition_price")
    last = inputs.get("last_price")
    present = [item for item in (allotment, acquisition) if item is not None and item.status != "missing"]
    if not present:
        return _result(
            rule,
            status="manual_review",
            reason="missing input: allotment or acquisition price",
            actual_text=None,
            consulted=_present(allotment, acquisition, last),
        )
    problem = _uncertain(tuple(present))
    if problem is not None:
        reason, ids = problem
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=None,
            consulted=tuple(present),
            input_ids=ids,
        )
    if last is not None and last.status != "missing":
        last_problem = _uncertain((last,))
        if last_problem is not None:
            reason, ids = last_problem
            return _result(
                rule,
                status="manual_review",
                reason=reason,
                actual_text=None,
                consulted=(*present, last),
                input_ids=ids,
            )
    prices = [(item.name, item.numeric) for item in present]
    if any(price is None or price <= 0 for _name, price in prices):
        return _result(
            rule,
            status="fail",
            reason="the acquisition price is not positive, so a stop cannot be set",
            actual_text=None,
            consulted=tuple(present),
        )
    percent = Decimal(rule.threshold)
    factor = Decimal(1) - percent / Decimal(100)
    triggers = [(name, price * factor) for name, price in prices if price is not None]
    details = {f"trigger_from_{name}": _fmt(quantize(trigger)) or "" for name, trigger in triggers}
    distinct = _prices_differ([price for _name, price in prices if price is not None])
    trigger_values = [trigger for _name, trigger in triggers]
    reported = quantize(trigger_values[0])
    text = ", ".join(f"{name} {_fmt(quantize(trigger))}" for name, trigger in triggers)
    consulted = tuple(present) if last is None or last.status == "missing" else (*present, last)
    if last is not None and last.status == "usable" and last.numeric is not None:
        if last.numeric <= min(trigger_values):
            return _result(
                rule,
                status="fail",
                reason="the latest price is at or below the stop-loss trigger",
                actual_numeric=reported,
                actual_text=text,
                consulted=consulted,
                details=details,
            )
    if distinct:
        return _result(
            rule,
            status="conditional",
            reason="allotment and acquisition prices differ, so more than one trigger was computed",
            actual_numeric=reported,
            actual_text=text,
            consulted=consulted,
            details=details,
        )
    return _result(
        rule,
        status="pass",
        reason="stop-loss trigger computed",
        actual_numeric=reported,
        actual_text=text,
        consulted=consulted,
        details=details,
    )


def _headroom(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult | None:
    limit_name = rule.limit_input or "limit"
    used_name = rule.used_input or "used"
    proposed_name = rule.proposed_input or "proposed_allocation"
    limit = inputs.get(limit_name)
    if limit is None or limit.status == "missing":
        return None
    used = inputs.get(used_name)
    proposed = inputs.get(proposed_name)
    problem = _named_gap(((limit_name, limit), (used_name, used), (proposed_name, proposed)))
    if (
        problem is not None
        or used is None
        or proposed is None
        or limit.numeric is None
        or used.numeric is None
        or proposed.numeric is None
    ):
        reason, ids = problem or (f"missing input: {used_name}", ())
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=None,
            consulted=_present(limit, used, proposed),
            input_ids=ids,
        )
    assert limit.numeric is not None and used.numeric is not None and proposed.numeric is not None
    bad = _bad_divisor(limit.numeric)
    if bad is not None:
        return _result(
            rule,
            status="manual_review",
            reason=bad,
            actual_text=None,
            consulted=(limit, used, proposed),
        )
    headroom = limit.numeric - used.numeric - proposed.numeric
    utilisation = (used.numeric + proposed.numeric) / limit.numeric * Decimal(100)
    watch = Decimal(rule.watch_utilisation_pct or "90")
    details = {
        "limit": _fmt(quantize(limit.numeric)) or "",
        "used": _fmt(quantize(used.numeric)) or "",
        "proposed": _fmt(quantize(proposed.numeric)) or "",
        "headroom": _fmt(quantize(headroom)) or "",
        "utilisation_pct": _fmt(quantize(utilisation)) or "",
        "limit_crore": _crore(limit.numeric),
        "used_crore": _crore(used.numeric),
        "proposed_crore": _crore(proposed.numeric),
        "headroom_crore": _crore(headroom),
    }
    text = (
        f"limit {_crore(limit.numeric)} crore, used {_crore(used.numeric)} crore, "
        f"proposed {_crore(proposed.numeric)} crore, headroom {_crore(headroom)} crore, "
        f"utilisation {_fmt(quantize(utilisation))}%"
    )
    if headroom < 0:
        status = "fail"
        reason = "proposed allocation exceeds the remaining headroom"
    elif utilisation >= watch:
        status = "conditional"
        reason = "headroom remains, and utilisation is at or above the watch level"
    else:
        status = "pass"
        reason = None
    return _result(
        rule,
        status=status,
        reason=reason,
        actual_numeric=quantize(headroom),
        actual_text=text,
        consulted=(limit, used, proposed),
        details=details,
    )


def _generic(rule: PolicyRuleDef, inputs: dict[str, PolicyInput]) -> CheckResult:
    item = inputs.get(rule.metric)
    problem = _uncertain((item,) if item is not None else ())
    if item is None or problem is not None or item.numeric is None:
        reason, ids = problem or (f"missing input: {rule.metric}", ())
        return _result(
            rule,
            status="manual_review",
            reason=reason,
            actual_text=None,
            consulted=_present(item),
            input_ids=ids,
        )
    threshold = Decimal(rule.threshold)
    ok = _compare(item.numeric, rule.comparator, threshold)
    return _result(
        rule,
        status="pass" if ok else "fail",
        reason=None if ok else f"{rule.metric} does not satisfy {rule.comparator} {rule.threshold}",
        actual_numeric=item.numeric,
        actual_text=_fmt(item.numeric),
        consulted=(item,),
    )


def _compare(value: Decimal, operator: str, threshold: Decimal) -> bool:
    if operator == "gte":
        return value >= threshold
    if operator == "gt":
        return value > threshold
    if operator == "lte":
        return value <= threshold
    if operator == "lt":
        return value < threshold
    if operator == "eq":
        return value == threshold
    return False


def _named_gap(
    named: tuple[tuple[str, PolicyInput | None], ...],
) -> tuple[str, tuple[str, ...]] | None:
    """Manual review when a required input is absent or not usable. Never a pass."""
    reasons: list[str] = []
    ids: list[str] = []
    for name, item in named:
        if item is None or item.status == "missing":
            reasons.append(f"missing input: {name}")
            if item is not None:
                ids.extend(_ids(item))
            continue
        if item.status != "usable":
            detail = item.reason or item.status
            reasons.append(f"{item.status}: {item.name} ({detail})")
            ids.extend(_ids(item))
    if not reasons:
        return None
    return "; ".join(reasons), tuple(dict.fromkeys(ids))


def _uncertain(items: tuple[PolicyInput, ...]) -> tuple[str, tuple[str, ...]] | None:
    return _named_gap(tuple((item.name, item) for item in items))


def _ids(item: PolicyInput) -> tuple[str, ...]:
    if item.input_ids:
        return item.input_ids
    if item.input_id:
        return (item.input_id,)
    return ()


def _result(
    rule: PolicyRuleDef,
    *,
    status: str,
    reason: str | None,
    actual_text: str | None,
    consulted: tuple[PolicyInput, ...],
    actual_numeric: Decimal | None = None,
    input_ids: tuple[str, ...] | None = None,
    details: dict[str, str] | None = None,
) -> CheckResult:
    ids = input_ids
    if ids is None:
        collected: list[str] = []
        for item in consulted:
            collected.extend(item.input_ids or ((item.input_id,) if item.input_id else ()))
        ids = tuple(dict.fromkeys(collected))
    lineage = tuple(_lineage_row(item) for item in consulted)
    stored = None if actual_numeric is None else quantize(actual_numeric)
    return CheckResult(
        rule_id=rule.id,
        policy_clause=rule.clause_text or rule.description,
        clause=rule.clause,
        threshold_text=_threshold_text(rule),
        operator=rule.comparator,
        unit=rule.unit,
        applicability=rule.applicability,
        metric=rule.metric,
        status=status,
        actual_numeric=stored,
        actual_text=actual_text,
        reason=reason,
        input_ids=ids,
        lineage=lineage,
        details=details or {},
    )


def _lineage_row(item: PolicyInput) -> dict[str, str | None]:
    return {
        "name": item.name,
        "status": item.status,
        "input_id": item.input_id,
        "value": _fmt(item.numeric) if item.numeric is not None else item.text,
        "reason": item.reason,
    }


def _threshold_text(rule: PolicyRuleDef) -> str:
    outlook = f" outlook {rule.outlook}" if rule.outlook else ""
    return f"{rule.comparator} {rule.threshold} {rule.unit}{outlook}".strip()


def _money_threshold(rule: PolicyRuleDef) -> Decimal:
    amount = Decimal(rule.threshold)
    if "crore" in rule.unit.lower():
        return amount * CRORE
    return amount


def _bad_divisor(value: Decimal) -> str | None:
    if value == 0:
        return "division by zero"
    if value < 0:
        return "negative denominator"
    return None


def _prices_differ(prices: list[Decimal]) -> bool:
    if len(prices) < 2:
        return False
    first = prices[0]
    return any(abs(price - first) > Decimal("0.01") for price in prices[1:])


def _pat_years(inputs: dict[str, PolicyInput]) -> list[tuple[str, PolicyInput]]:
    found: list[tuple[str, PolicyInput]] = []
    for key, item in inputs.items():
        if not key.startswith("pat:"):
            continue
        period = key.split(":", 1)[1]
        if len(period) == 6 and period.startswith("FY") and period[2:].isdigit():
            found.append((period, item))
    return found


def _pat_text(items: list[PolicyInput]) -> str:
    parts = []
    for item in items:
        parts.append(f"{item.name} {_fmt(item.numeric)}")
    return ", ".join(parts)


def _pair_text(lower: PolicyInput | None, upper: PolicyInput | None) -> str:
    return f"lower {_crore_input(lower)} crore, upper {_crore_input(upper)} crore"


def _crore_input(item: PolicyInput | None) -> str:
    if item is None or item.numeric is None:
        return "missing"
    return _crore(item.numeric)


def _crore(rupees: Decimal) -> str:
    return _fmt(quantize(rupees / CRORE)) or ""


def _text(item: PolicyInput | None) -> str | None:
    if item is None:
        return None
    return item.text


def _fmt(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


def _present(*items: PolicyInput | None) -> tuple[PolicyInput, ...]:
    return tuple(item for item in items if item is not None)
