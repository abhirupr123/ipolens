"""Anchor concentration, from the hand-worked Northwind book."""

from decimal import Decimal

from ipolens.anchor_math import anchor_results
from ipolens.engine import Fact
from ipolens.field_schema import fact_key

_CRORE = Decimal("10000000")
_BOOK = (
    ("Harbour Mutual Fund", "MF", "64"),
    ("Northline FPI", "FPI", "48"),
    ("Cedar Insurance", "insurer", "38.40"),
    ("Ridge Mutual Fund", "MF", "32"),
    ("Delta Pension", "pension", "25.60"),
    ("Oak AIF", "AIF", "22.40"),
    ("Sable Mutual Fund", "MF", "19.20"),
    ("Meridian FPI", "FPI", "16"),
    ("Plain Insurance", "insurer", "12.80"),
    ("Kiln Corporate", "corporate", "10"),
    ("Wren Family Office", "family office", "8"),
    ("Brook Trust", "trust", "6"),
)


def _rupees(crore: str) -> Decimal:
    return (Decimal(crore) * _CRORE).quantize(Decimal("0.000001"))


def _facts() -> dict[str, Fact]:
    facts = {
        fact_key("issue_size"): Fact(status="usable", numeric=_rupees("1200"), field_ids=("issue",)),
        fact_key("qib_portion"): Fact(status="usable", numeric=_rupees("600"), field_ids=("qib",)),
    }
    for name, category, crore in _BOOK:
        facts[fact_key("anchor_amount", entity_label=name)] = Fact(
            status="usable",
            numeric=_rupees(crore),
            field_ids=(name,),
        )
        facts[fact_key("anchor_category", entity_label=name)] = Fact(
            status="usable",
            text=category,
            field_ids=(name,),
        )
        facts[fact_key("anchor_shares", entity_label=name)] = Fact(
            status="usable",
            numeric=Decimal("1"),
            field_ids=(name,),
        )
    return facts


def _value(results: dict, formula_id: str, period: str) -> str:
    row = results[(formula_id, period)]
    assert row.exception_status == "none"
    assert row.result is not None
    return format(row.result, "f")


def test_anchor_concentration_matches_the_hand_working():
    results = {(row.formula_id, row.period): row for row in anchor_results(_facts())}
    assert _value(results, "anchor_portion_of_issue_pct", "anchor") == "25.200000"
    assert _value(results, "anchor_portion_of_qib_pct", "anchor") == "50.400000"
    assert _value(results, "anchor_top5_concentration_pct", "anchor") == "68.783069"
    assert _value(results, "anchor_top10_concentration_pct", "anchor") == "95.370370"
    assert _value(results, "anchor_category_mix", "MF") == "38.095238"
    assert _value(results, "anchor_category_mix", "FPI") == "21.164021"
    assert _value(results, "anchor_category_mix", "insurer") == "16.931217"


def test_a_short_book_reports_the_whole_book_as_the_top_slice():
    facts = {
        fact_key("anchor_amount", entity_label="One"): Fact(
            status="usable", numeric=_rupees("10"), field_ids=("a",)
        ),
        fact_key("anchor_amount", entity_label="Two"): Fact(
            status="usable", numeric=_rupees("10"), field_ids=("b",)
        ),
        fact_key("anchor_category", entity_label="One"): Fact(status="usable", text="MF", field_ids=("a",)),
        fact_key("anchor_category", entity_label="Two"): Fact(status="usable", text="FPI", field_ids=("b",)),
    }
    results = {(row.formula_id, row.period): row for row in anchor_results(facts)}
    assert _value(results, "anchor_top5_concentration_pct", "anchor") == "100.000000"
    assert _value(results, "anchor_top10_concentration_pct", "anchor") == "100.000000"


def test_no_anchor_amount_emits_no_formulas():
    facts = {fact_key("issue_size"): Fact(status="usable", numeric=_rupees("1200"), field_ids=("issue",))}
    assert anchor_results(facts) == []
