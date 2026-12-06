"""Anchor-book formulas. No database and no model.

The book is omitted entirely when the deal has no anchor amount. A deal
without an anchor file then does not grow a set of blocked calculations.
When any cited amount is missing, unverified, or in conflict, the book is
blocked. One bad name is not dropped from the total.
"""

from decimal import Decimal

from ipolens import formulas
from ipolens.engine import Fact, _denominator, _finish, _gate
from ipolens.field_schema import fact_key, split_fact_key

_PERIOD = "anchor"


def anchor_results(facts: dict[str, Fact]) -> list:
    entries = _entries(facts)
    if not entries:
        return []
    amount_keys = tuple(item[0] for item in entries)
    amount_problem = _gate(facts, amount_keys)
    results: list = []
    if amount_problem:
        status, reason = amount_problem
        results.extend(_blocked_book(facts, amount_keys, status, reason))
        return results
    numbers = []
    for key in amount_keys:
        value = facts[key].numeric
        assert value is not None
        numbers.append(value)
    total = sum(numbers, start=Decimal(0))
    results.append(
        _finish(
            "anchor_total_amount",
            "sum of cited anchor amounts",
            _PERIOD,
            "INR",
            facts=facts,
            keys=amount_keys,
            result=total,
        )
    )
    results.append(_shares_total(facts, entries))
    results.append(_portion(facts, amount_keys, total, "issue_size", "anchor_portion_of_issue_pct"))
    results.append(_portion(facts, amount_keys, total, "qib_portion", "anchor_portion_of_qib_pct"))
    total_problem = _denominator(total)
    if total_problem:
        status, reason = total_problem
        for formula_id, count in (
            ("anchor_top5_concentration_pct", 5),
            ("anchor_top10_concentration_pct", 10),
        ):
            results.append(
                _finish(
                    formula_id,
                    f"sum of the largest {count} anchor amounts / total anchor amount * 100",
                    _PERIOD,
                    "percent",
                    facts=facts,
                    keys=amount_keys,
                    exception_status=status,
                    reason=f"{reason}: anchor_total_amount",
                )
            )
        results.append(
            _finish(
                "anchor_category_mix",
                "category amount / total anchor amount * 100",
                _PERIOD,
                "percent",
                facts=facts,
                keys=amount_keys,
                exception_status=status,
                reason=f"{reason}: anchor_total_amount",
            )
        )
        return results
    for formula_id, count in (
        ("anchor_top5_concentration_pct", 5),
        ("anchor_top10_concentration_pct", 10),
    ):
        results.append(
            _finish(
                formula_id,
                f"sum of the largest {count} anchor amounts / total anchor amount * 100",
                _PERIOD,
                "percent",
                facts=facts,
                keys=amount_keys,
                result=formulas.top_concentration(numbers, count, rounded=False),
            )
        )
    results.extend(_category_mix(facts, entries, numbers, amount_keys))
    return results


def _entries(facts: dict[str, Fact]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for key in facts:
        name, _period, entity = split_fact_key(key)
        if name == "anchor_amount" and entity:
            found.append((key, entity))
    found.sort(key=lambda item: item[1])
    return found


def _blocked_book(facts: dict[str, Fact], keys: tuple[str, ...], status: str, reason: str) -> list:
    rows = [
        ("anchor_total_amount", "sum of cited anchor amounts", "INR"),
        ("anchor_total_shares", "sum of cited anchor shares", "shares"),
        ("anchor_portion_of_issue_pct", "total anchor amount / issue size * 100", "percent"),
        ("anchor_portion_of_qib_pct", "total anchor amount / QIB portion * 100", "percent"),
        ("anchor_top5_concentration_pct", "largest 5 anchor amounts / total * 100", "percent"),
        ("anchor_top10_concentration_pct", "largest 10 anchor amounts / total * 100", "percent"),
        ("anchor_category_mix", "category amount / total anchor amount * 100", "percent"),
    ]
    return [
        _finish(
            formula_id,
            expression,
            _PERIOD,
            unit,
            facts=facts,
            keys=keys,
            exception_status=status,
            reason=reason,
        )
        for formula_id, expression, unit in rows
    ]


def _shares_total(facts: dict[str, Fact], entries: list[tuple[str, str]]):
    keys = tuple(fact_key("anchor_shares", entity_label=entity) for _key, entity in entries)
    problem = _gate(facts, keys)
    if problem:
        return _finish(
            "anchor_total_shares",
            "sum of cited anchor shares",
            _PERIOD,
            "shares",
            facts=facts,
            keys=keys,
            exception_status=problem[0],
            reason=problem[1],
        )
    total = Decimal(0)
    for key in keys:
        value = facts[key].numeric
        assert value is not None
        total += value
    return _finish(
        "anchor_total_shares",
        "sum of cited anchor shares",
        _PERIOD,
        "shares",
        facts=facts,
        keys=keys,
        result=total,
    )


def _portion(
    facts: dict[str, Fact], amount_keys: tuple[str, ...], total: Decimal, whole_name: str, formula_id: str
):
    whole_key = fact_key(whole_name)
    keys = (*amount_keys, whole_key)
    label = "issue size" if whole_name == "issue_size" else "QIB portion"
    expression = f"total anchor amount / {label} * 100"
    problem = _gate(facts, (whole_key,))
    if problem:
        return _finish(
            formula_id,
            expression,
            _PERIOD,
            "percent",
            facts=facts,
            keys=keys,
            exception_status=problem[0],
            reason=problem[1],
        )
    whole = facts[whole_key].numeric
    assert whole is not None
    bad = _denominator(whole)
    if bad:
        return _finish(
            formula_id,
            expression,
            _PERIOD,
            "percent",
            facts=facts,
            keys=keys,
            exception_status=bad[0],
            reason=f"{bad[1]}: {whole_name}",
        )
    return _finish(
        formula_id,
        expression,
        _PERIOD,
        "percent",
        facts=facts,
        keys=keys,
        result=formulas.share_of_total(total, whole, rounded=False),
    )


def _category_mix(
    facts: dict[str, Fact],
    entries: list[tuple[str, str]],
    numbers: list[Decimal],
    amount_keys: tuple[str, ...],
) -> list:
    grouped: dict[str, list[Decimal]] = {}
    category_keys: dict[str, list[str]] = {}
    for (amount_key, entity), number in zip(entries, numbers, strict=True):
        del amount_key
        cat_key = fact_key("anchor_category", entity_label=entity)
        category = facts.get(cat_key)
        # Category is a printed label. It has no numeric value, so the numeric gate does not apply.
        if category is None or category.status != "usable":
            return [
                _finish(
                    "anchor_category_mix",
                    "category amount / total anchor amount * 100",
                    _PERIOD,
                    "percent",
                    facts=facts,
                    keys=(*amount_keys, cat_key),
                    exception_status="blocked",
                    reason=f"missing input: anchor_category:{entity}",
                )
            ]
        label = (category.text or "").strip()[:40]
        if not label:
            return [
                _finish(
                    "anchor_category_mix",
                    "category amount / total anchor amount * 100",
                    _PERIOD,
                    "percent",
                    facts=facts,
                    keys=(*amount_keys, cat_key),
                    exception_status="blocked",
                    reason=f"missing input: anchor_category:{entity}",
                )
            ]
        grouped.setdefault(label, []).append(number)
        category_keys.setdefault(label, []).append(cat_key)
    total = sum(numbers, start=Decimal(0))
    rows = []
    for label in sorted(grouped):
        part = sum(grouped[label], start=Decimal(0))
        keys = tuple(amount_keys) + tuple(category_keys[label])
        rows.append(
            _finish(
                "anchor_category_mix",
                f"sum of {label} anchor amounts / total anchor amount * 100",
                label,
                "percent",
                facts=facts,
                keys=keys,
                result=formulas.share_of_total(part, total, rounded=False),
            )
        )
    return rows
