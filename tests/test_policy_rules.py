"""Each sample rule: pass, fail, conditional, and manual review. Limits report headroom."""

from decimal import Decimal

import pytest

from ipolens.policies import load_sample_policy
from ipolens.policy_engine import PolicyInput, evaluate, evaluate_rule

CRORE = Decimal("10000000")


def _num(name: str, value: str, status: str = "usable", iid: str | None = None) -> PolicyInput:
    return PolicyInput(
        name=name,
        status=status,
        numeric=Decimal(value),
        input_id=iid or name,
    )


def _text(name: str, value: str, status: str = "usable", iid: str | None = None) -> PolicyInput:
    return PolicyInput(name=name, status=status, text=value, input_id=iid or name, numeric=None)


def _rule(rule_id: str):
    pack = load_sample_policy()
    return next(rule for rule in pack.rules if rule.id == rule_id)


def _check(rule_id: str, inputs: dict[str, PolicyInput]):
    result = evaluate_rule(_rule(rule_id), inputs)
    assert result is not None
    return result


def test_rating_floor_pass_fail_conditional_and_manual_review():
    assert _check("RATING_FLOOR", {"credit_rating": _text("credit_rating", "BBB- stable")}).status == "pass"
    assert _check("RATING_FLOOR", {"credit_rating": _text("credit_rating", "AAA Stable")}).status == "pass"
    failed = _check("RATING_FLOOR", {"credit_rating": _text("credit_rating", "BB+ stable")})
    assert failed.status == "fail"
    watch = _check("RATING_FLOOR", {"credit_rating": _text("credit_rating", "A+ negative watch")})
    assert watch.status == "conditional"
    positive = _check("RATING_FLOOR", {"credit_rating": _text("credit_rating", "BBB positive watch")})
    assert positive.status == "conditional"
    conflict = PolicyInput(
        name="credit_rating",
        status="conflict",
        text="AAA stable",
        input_id="rating-a",
        input_ids=("rating-a", "rating-b"),
    )
    manual = _check("RATING_FLOOR", {"credit_rating": conflict})
    assert manual.status == "manual_review"
    assert manual.input_ids == ("rating-a", "rating-b")
    assert "conflict" in (manual.reason or "")
    low = _text("credit_rating", "AAA stable", status="low_confidence", iid="rating-low")
    assert _check("RATING_FLOOR", {"credit_rating": low}).status == "manual_review"
    assert _check("RATING_FLOOR", {}).status == "manual_review"


def test_market_cap_is_judged_at_both_ends_of_the_band():
    floor = str(Decimal(2000) * CRORE)
    above = str(Decimal(2500) * CRORE)
    below = str(Decimal(1000) * CRORE)
    both = {
        "post_issue_mcap_lower": _num("post_issue_mcap_lower", above, iid="mcap-l"),
        "post_issue_mcap_upper": _num("post_issue_mcap_upper", above, iid="mcap-u"),
    }
    assert _check("POST_ISSUE_MCAP_MIN", both).status == "pass"
    failed = {
        "post_issue_mcap_lower": _num("post_issue_mcap_lower", below),
        "post_issue_mcap_upper": _num("post_issue_mcap_upper", below),
    }
    assert _check("POST_ISSUE_MCAP_MIN", failed).status == "fail"
    split = {
        "post_issue_mcap_lower": _num("post_issue_mcap_lower", below),
        "post_issue_mcap_upper": _num("post_issue_mcap_upper", above),
    }
    conditional = _check("POST_ISSUE_MCAP_MIN", split)
    assert conditional.status == "conditional"
    assert "one end" in (conditional.reason or "")
    # The floor itself passes. One rupee under it fails.
    at_floor = {
        "post_issue_mcap_lower": _num("post_issue_mcap_lower", floor),
        "post_issue_mcap_upper": _num("post_issue_mcap_upper", floor),
    }
    assert _check("POST_ISSUE_MCAP_MIN", at_floor).status == "pass"
    unverified = _num("post_issue_mcap_lower", above, status="unverified", iid="mcap-bad")
    manual = _check(
        "POST_ISSUE_MCAP_MIN",
        {"post_issue_mcap_lower": unverified, "post_issue_mcap_upper": _num("post_issue_mcap_upper", above)},
    )
    assert manual.status == "manual_review"
    assert "mcap-bad" in manual.input_ids
    assert _check("POST_ISSUE_MCAP_MIN", {}).status == "manual_review"


def test_profitability_requires_each_of_the_three_preceding_years():
    years = {
        "pat:FY2022": _num("pat:FY2022", "250000000"),
        "pat:FY2023": _num("pat:FY2023", "400000000"),
        "pat:FY2024": _num("pat:FY2024", "600000000"),
    }
    assert _check("PROFITABILITY_YEARS", years).status == "pass"
    loss = dict(years)
    loss["pat:FY2023"] = _num("pat:FY2023", "-1")
    assert _check("PROFITABILITY_YEARS", loss).status == "fail"
    even = dict(years)
    even["pat:FY2022"] = _num("pat:FY2022", "0")
    conditional = _check("PROFITABILITY_YEARS", even)
    assert conditional.status == "conditional"
    gap = dict(years)
    del gap["pat:FY2023"]
    assert _check("PROFITABILITY_YEARS", gap).status == "manual_review"
    low = dict(years)
    low["pat:FY2024"] = _num("pat:FY2024", "600000000", status="low_confidence", iid="pat-low")
    manual = _check("PROFITABILITY_YEARS", low)
    assert manual.status == "manual_review"
    assert "pat-low" in manual.input_ids


def test_free_float_pass_fail_conditional_and_manual_review():
    passed = _check(
        "FREE_FLOAT_MIN_PCT",
        {"post_issue_free_float_pct": _num("post_issue_free_float_pct", "10")},
    )
    assert passed.status == "pass"
    assert (
        _check(
            "FREE_FLOAT_MIN_PCT",
            {"post_issue_free_float_pct": _num("post_issue_free_float_pct", "9.99")},
        ).status
        == "fail"
    )
    # Calculated free float clears 10 percent. The printed promoter holding implies 5 percent.
    conditional = _check(
        "FREE_FLOAT_MIN_PCT",
        {
            "post_issue_free_float_pct": _num("post_issue_free_float_pct", "12"),
            "promoter_post_issue_pct": _num("promoter_post_issue_pct", "95"),
        },
    )
    assert conditional.status == "conditional"
    conflict = _num("post_issue_free_float_pct", "20", status="conflict", iid="ff-1")
    manual = _check("FREE_FLOAT_MIN_PCT", {"post_issue_free_float_pct": conflict})
    assert manual.status == "manual_review"
    assert manual.input_ids == ("ff-1",)


def test_holding_limit_uses_the_proposed_allocation():
    lower = str(Decimal(2000) * CRORE)
    upper = str(Decimal(4000) * CRORE)
    band = {
        "post_issue_mcap_lower": _num("post_issue_mcap_lower", lower),
        "post_issue_mcap_upper": _num("post_issue_mcap_upper", upper),
    }
    small = {**band, "proposed_allocation": _num("proposed_allocation", str(Decimal(10) * CRORE))}
    assert _check("HOLDING_LIMIT_PCT", small).status == "pass"
    large = {**band, "proposed_allocation": _num("proposed_allocation", str(Decimal(50) * CRORE))}
    assert _check("HOLDING_LIMIT_PCT", large).status == "fail"
    # 30 crore is 1.5 percent of the lower cap and 0.75 percent of the upper cap.
    split = {**band, "proposed_allocation": _num("proposed_allocation", str(Decimal(30) * CRORE))}
    assert _check("HOLDING_LIMIT_PCT", split).status == "conditional"
    assert _check("HOLDING_LIMIT_PCT", band).status == "manual_review"
    missing_reason = _check("HOLDING_LIMIT_PCT", band).reason or ""
    assert "proposed_allocation" in missing_reason


def test_group_concentration_adds_existing_exposure():
    proposed = _num("proposed_allocation", str(Decimal(10) * CRORE))
    group = _num("existing_group_exposure", str(Decimal(10) * CRORE))
    industry = _num("existing_industry_exposure", str(Decimal(10) * CRORE))
    assert (
        _check(
            "GROUP_CONCENTRATION_MAX",
            {
                "proposed_allocation": proposed,
                "existing_group_exposure": group,
                "existing_industry_exposure": industry,
            },
        ).status
        == "pass"
    )
    over = {
        "proposed_allocation": _num("proposed_allocation", str(Decimal(40) * CRORE)),
        "existing_group_exposure": _num("existing_group_exposure", str(Decimal(20) * CRORE)),
        "existing_industry_exposure": _num("existing_industry_exposure", str(Decimal(20) * CRORE)),
    }
    assert _check("GROUP_CONCENTRATION_MAX", over).status == "fail"
    split = {
        "proposed_allocation": proposed,
        "existing_group_exposure": group,
        "existing_industry_exposure": _num("existing_industry_exposure", str(Decimal(50) * CRORE)),
    }
    assert _check("GROUP_CONCENTRATION_MAX", split).status == "conditional"
    absent = _check("GROUP_CONCENTRATION_MAX", {"proposed_allocation": proposed})
    assert absent.status == "manual_review"
    assert "existing exposure" in (absent.reason or "")


def test_stop_loss_reports_the_trigger_price():
    passed = _check("STOP_LOSS_PCT", {"allotment_price": _num("allotment_price", "100")})
    assert passed.status == "pass"
    assert passed.actual_numeric == Decimal("95.000000")
    assert passed.details["trigger_from_allotment_price"] == "95.000000"
    breached = _check(
        "STOP_LOSS_PCT",
        {
            "allotment_price": _num("allotment_price", "100"),
            "last_price": _num("last_price", "90"),
        },
    )
    assert breached.status == "fail"
    two_prices = _check(
        "STOP_LOSS_PCT",
        {
            "allotment_price": _num("allotment_price", "100"),
            "acquisition_price": _num("acquisition_price", "80"),
        },
    )
    assert two_prices.status == "conditional"
    assert two_prices.details["trigger_from_acquisition_price"] == "76.000000"
    assert _check("STOP_LOSS_PCT", {}).status == "manual_review"
    assert _check("STOP_LOSS_PCT", {"allotment_price": _num("allotment_price", "0")}).status == "fail"


@pytest.mark.parametrize(
    ("rule_id", "limit", "used", "proposed", "headroom_crore", "utilisation"),
    [
        ("ISSUER_LIMIT", "100", "40", "10", "50.000000", "50.000000"),
        ("ANNUAL_LIMIT", "200", "50", "25", "125.000000", "37.500000"),
        ("EXPOSURE_LIMIT", "80", "10", "10", "60.000000", "25.000000"),
    ],
)
def test_limit_headroom(rule_id, limit, used, proposed, headroom_crore, utilisation):
    rule = _rule(rule_id)
    assert rule.limit_input and rule.used_input and rule.proposed_input
    inputs = {
        rule.limit_input: _num(rule.limit_input, str(Decimal(limit) * CRORE)),
        rule.used_input: _num(rule.used_input, str(Decimal(used) * CRORE)),
        rule.proposed_input: _num(rule.proposed_input, str(Decimal(proposed) * CRORE)),
    }
    result = _check(rule_id, inputs)
    assert result.status == "pass"
    assert result.details["limit_crore"] == f"{Decimal(limit)}.000000"
    assert result.details["used_crore"] == f"{Decimal(used)}.000000"
    assert result.details["proposed_crore"] == f"{Decimal(proposed)}.000000"
    assert result.details["headroom_crore"] == headroom_crore
    assert result.details["utilisation_pct"] == utilisation
    assert result.actual_numeric == Decimal(headroom_crore) * CRORE


def test_a_limit_near_the_cap_is_conditional_and_a_breach_fails():
    rule = _rule("ISSUER_LIMIT")
    assert rule.limit_input and rule.used_input and rule.proposed_input
    near = {
        rule.limit_input: _num(rule.limit_input, str(Decimal(100) * CRORE)),
        rule.used_input: _num(rule.used_input, str(Decimal(80) * CRORE)),
        rule.proposed_input: _num(rule.proposed_input, str(Decimal(15) * CRORE)),
    }
    assert _check("ISSUER_LIMIT", near).status == "conditional"
    over = {
        rule.limit_input: _num(rule.limit_input, str(Decimal(100) * CRORE)),
        rule.used_input: _num(rule.used_input, str(Decimal(80) * CRORE)),
        rule.proposed_input: _num(rule.proposed_input, str(Decimal(30) * CRORE)),
    }
    assert _check("ISSUER_LIMIT", over).status == "fail"
    assert evaluate_rule(rule, {}) is None


def test_zero_and_negative_limits_are_not_a_utilisation_percent():
    rule = _rule("EXPOSURE_LIMIT")
    assert rule.limit_input and rule.used_input and rule.proposed_input
    zero = {
        rule.limit_input: _num(rule.limit_input, "0"),
        rule.used_input: _num(rule.used_input, "1"),
        rule.proposed_input: _num(rule.proposed_input, "1"),
    }
    assert "division by zero" in (_check("EXPOSURE_LIMIT", zero).reason or "")
    negative = {
        rule.limit_input: _num(rule.limit_input, "-5"),
        rule.used_input: _num(rule.used_input, "1"),
        rule.proposed_input: _num(rule.proposed_input, "1"),
    }
    assert _check("EXPOSURE_LIMIT", negative).status == "manual_review"
    assert "negative denominator" in (_check("EXPOSURE_LIMIT", negative).reason or "")


def test_unknown_or_unconfirmed_pack_blocks_every_conclusion():
    pack = load_sample_policy()
    assert pack.confirmed is True
    for known, confirmed in ((False, True), (True, False), (False, False)):
        result = evaluate(pack, {}, known=known, confirmed=confirmed)
        assert result.overall_status == "blocked"
        assert result.overall_reason == "policy pack version is unknown or unconfirmed"
        assert result.checks
        assert {item.status for item in result.checks} == {"blocked"}


def test_sample_pack_stores_clause_text_operator_and_applicability():
    pack = load_sample_policy()
    by_id = {rule.id: rule for rule in pack.rules}
    for rule_id in (
        "RATING_FLOOR",
        "POST_ISSUE_MCAP_MIN",
        "PROFITABILITY_YEARS",
        "FREE_FLOAT_MIN_PCT",
        "HOLDING_LIMIT_PCT",
        "GROUP_CONCENTRATION_MAX",
        "STOP_LOSS_PCT",
    ):
        rule = by_id[rule_id]
        assert rule.clause
        assert rule.clause_text
        assert rule.comparator
        assert rule.unit
        assert rule.applicability
        assert rule.metric
