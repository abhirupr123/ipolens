"""Synthetic offer-document text. Generated into a PDF by tests and by the demo command.

This is not a filing. The numbers are chosen so the formulas have exact
hand checks. Nothing here is copied from a real prospectus.
"""


def rhp_pages() -> list[str]:
    issue = "\n".join(
        [
            "Northwind Sensors Limited",
            "Price band: INR 320 to INR 337 per share",
            "Lot size: 44 shares",
            "Issue size: INR 1,200.00 crore",
            "Fresh issue: INR 800.00 crore",
            "Offer for sale: INR 400.00 crore",
            "Issue opens: 2026-11-03",
            "Issue closes: 2026-11-05",
            "Listing exchanges: NSE, BSE",
            "Pre-issue shares outstanding: 50,000,000",
            "Fresh issue shares: 25,000,000",
            "Promoter pre-issue shares: 40,000,000",
            "Promoter post-issue shares: 40,000,000",
            "Promoter pre-issue holding: 80.00%",
            "Promoter post-issue holding: 53.33%",
            "Post-issue public shares: 35,000,000",
            "Objects of the issue: The fresh issue proceeds will fund the manufacturing expansion.",
        ]
    )
    financials = "\n".join(
        [
            (
                "Financial year | Revenue | EBITDA | EBIT | PAT | Net worth | "
                "Borrowings | Cash | Shares outstanding"
            ),
            (
                "FY2024 | 500.00 crore | 100.00 crore | 80.00 crore | 60.00 crore | "
                "250.00 crore | 50.00 crore | 20.00 crore | 50,000,000"
            ),
            (
                "FY2023 | 400.00 crore | 70.00 crore | 55.00 crore | 40.00 crore | "
                "200.00 crore | 60.00 crore | 15.00 crore | 48,000,000"
            ),
            (
                "FY2022 | 320.00 crore | 50.00 crore | 40.00 crore | 25.00 crore | "
                "160.00 crore | 70.00 crore | 10.00 crore | 48,000,000"
            ),
        ]
    )
    peers = "\n".join(
        [
            "Peer | P/E | EV/EBITDA | P/B",
            "Alpha | 25.00 | 14.00 | 3.50",
            "Beta | 30.00 | 16.00 | 4.00",
            "Credit rating: BBB+ stable",
            "Key risk factors: Customer concentration could reduce revenue.",
        ]
    )
    return [issue, financials, peers]


def conflicting_price_page() -> str:
    """Same upper price, a different lower price, and the same lot size."""
    return "\n".join(
        [
            "Northwind Sensors Limited",
            "Price band: INR 300 to INR 337 per share",
            "Lot size: 44 shares",
        ]
    )
