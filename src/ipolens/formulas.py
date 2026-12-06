"""Pure formula functions. Decimal only. No model, no database, no clock.

Each function assumes its caller has already rejected a missing, unverified,
or conflicting input, and has already rejected a zero or negative denominator
when the formula cannot be evaluated. The caller records that rejection.
These functions do not invent a substitute input.

Arithmetic uses the full Decimal value. `quantize` runs only on the value
that will be stored, and only when `rounded` is true. A caller that chains
formulas passes `rounded=False` and quantizes once at the end, so a repeating
intermediate is not shortened before the next division.
"""

from decimal import Decimal

from ipolens.money import quantize


def _store(value: Decimal, rounded: bool) -> Decimal:
    return quantize(value) if rounded else value


def post_issue_shares(
    pre_issue_shares: Decimal, fresh_issue_shares: Decimal, *, rounded: bool = True
) -> Decimal:
    """Shares after the issue. An offer for sale does not add shares."""
    return _store(pre_issue_shares + fresh_issue_shares, rounded)


def market_cap(price_per_share: Decimal, shares: Decimal, *, rounded: bool = True) -> Decimal:
    return _store(price_per_share * shares, rounded)


def price_to_earnings(
    price_per_share: Decimal, pat: Decimal, shares: Decimal, *, rounded: bool = True
) -> Decimal:
    """Post-issue P/E on restated PAT. EPS is PAT divided by post-issue shares."""
    earnings_per_share = pat / shares
    return _store(price_per_share / earnings_per_share, rounded)


def enterprise_value(
    market_cap_value: Decimal, borrowings: Decimal, cash: Decimal, *, rounded: bool = True
) -> Decimal:
    return _store(market_cap_value + borrowings - cash, rounded)


def ev_to_ebitda(
    market_cap_value: Decimal,
    borrowings: Decimal,
    cash: Decimal,
    ebitda: Decimal,
    *,
    rounded: bool = True,
) -> Decimal:
    # Divide the unrounded enterprise value. Quantizing it first would move the ratio.
    enterprise = market_cap_value + borrowings - cash
    return _store(enterprise / ebitda, rounded)


def price_to_book(market_cap_value: Decimal, net_worth: Decimal, *, rounded: bool = True) -> Decimal:
    return _store(market_cap_value / net_worth, rounded)


def return_on_net_worth(pat: Decimal, net_worth: Decimal, *, rounded: bool = True) -> Decimal:
    """PAT / net worth, in percent."""
    return _store(pat / net_worth * Decimal(100), rounded)


def return_on_capital_employed(
    ebit: Decimal, net_worth: Decimal, borrowings: Decimal, *, rounded: bool = True
) -> Decimal:
    """EBIT / (net worth + total borrowings), in percent. EBITDA is not EBIT."""
    return _store(ebit / (net_worth + borrowings) * Decimal(100), rounded)


def debt_to_equity(borrowings: Decimal, net_worth: Decimal, *, rounded: bool = True) -> Decimal:
    return _store(borrowings / net_worth, rounded)


def margin(numerator: Decimal, revenue: Decimal, *, rounded: bool = True) -> Decimal:
    """EBITDA or PAT margin, in percent."""
    return _store(numerator / revenue * Decimal(100), rounded)


def cagr(latest: Decimal, oldest: Decimal, intervals: int, *, rounded: bool = True) -> Decimal:
    """Compound annual growth over `intervals` steps, in percent.

    Three year-end points are two intervals. FY2022 to FY2024 is intervals=2.
    """
    if intervals <= 0:
        raise ValueError("intervals must be positive")
    if oldest <= 0 or latest < 0:
        raise ValueError("cagr requires a positive start and a non-negative end")
    growth = (latest / oldest) ** (Decimal(1) / Decimal(intervals))
    return _store((growth - Decimal(1)) * Decimal(100), rounded)


def free_float_percent(
    public_shares: Decimal, post_issue_share_count: Decimal, *, rounded: bool = True
) -> Decimal:
    """Public shares / post-issue shares, in percent. Not 100 minus the promoter percent."""
    return _store(public_shares / post_issue_share_count * Decimal(100), rounded)


def promoter_dilution(
    pre_issue_percent: Decimal, post_issue_percent: Decimal, *, rounded: bool = True
) -> Decimal:
    """Fall in the printed promoter holding, in percentage points."""
    return _store(pre_issue_percent - post_issue_percent, rounded)


def fresh_issue_share(fresh_issue: Decimal, issue_size: Decimal, *, rounded: bool = True) -> Decimal:
    """Fresh issue amount / total issue amount, in percent. Not capped."""
    return _store(fresh_issue / issue_size * Decimal(100), rounded)


def median(values: list[Decimal], *, rounded: bool = True) -> Decimal:
    if not values:
        raise ValueError("median requires at least one value")
    ordered = sorted(values)
    count = len(ordered)
    mid = count // 2
    if count % 2 == 1:
        return _store(ordered[mid], rounded)
    return _store((ordered[mid - 1] + ordered[mid]) / 2, rounded)


def share_of_total(part: Decimal, whole: Decimal, *, rounded: bool = True) -> Decimal:
    """`part / whole`, in percent. The caller has already rejected a bad denominator."""
    return _store(part / whole * Decimal(100), rounded)


def top_concentration(amounts: list[Decimal], count: int, *, rounded: bool = True) -> Decimal:
    """Share of the largest `count` amounts in the total, in percent.

    A book shorter than `count` uses every name, so the result is 100. That is
    the share of the largest names, not a statement that the book is concentrated
    beyond its own length.
    """
    if count <= 0:
        raise ValueError("count must be positive")
    ordered = sorted(amounts, reverse=True)
    total = sum(ordered, start=Decimal(0))
    chosen = sum(ordered[:count], start=Decimal(0))
    return _store(chosen / total * Decimal(100), rounded)


def premium_to_median(issuer: Decimal, peer_median: Decimal, *, rounded: bool = True) -> Decimal:
    """Issuer multiple / peer median, minus one, in percent. Not an average of the two."""
    return _store((issuer / peer_median - Decimal(1)) * Decimal(100), rounded)
