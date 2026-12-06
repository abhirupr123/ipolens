"""The IPO working workbook. Calculated cells are Excel formulas.

The cell to the right of a formula is the calculation engine's decimal, stored
as text so it stays exact. A reviewer follows the formula. A test recomputes
it in Decimal and compares the two.
"""

from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from ipolens.output_templates import OutputTemplateDef
from ipolens.working import FactView, MetricView, WorkingSnapshot

_STAMP = datetime(2026, 12, 6, tzinfo=UTC)
_HEADER = PatternFill("solid", fgColor="1F4E79")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_WRAP = Alignment(wrap_text=True, vertical="top")

_ISSUE_FIELDS = (
    "issue_size",
    "fresh_issue",
    "offer_for_sale",
    "price_band_lower",
    "price_band_upper",
    "lot_size",
    "issue_open_date",
    "issue_close_date",
    "pre_issue_shares",
    "fresh_issue_shares",
    "qib_portion",
    "listing_exchanges",
    "credit_rating",
)
_ISSUE_NAMES = {
    "issue_size": "IssueSize",
    "qib_portion": "QibPortion",
    "price_band_lower": "PriceLower",
    "price_band_upper": "PriceUpper",
    "pre_issue_shares": "PreIssueShares",
    "fresh_issue_shares": "FreshIssueShares",
}
_FINANCIALS = (
    "revenue",
    "ebitda",
    "ebit",
    "pat",
    "net_worth",
    "total_borrowings",
    "cash",
    "shares_outstanding",
)
_LIMITS = (
    ("ISSUER_LIMIT", "issuer_limit", "issuer_used", "Issuer"),
    ("ANNUAL_LIMIT", "annual_limit", "annual_used", "Annual"),
    ("EXPOSURE_LIMIT", "exposure_limit", "exposure_used", "Exposure"),
)


def build_workbook(snapshot: WorkingSnapshot, template: OutputTemplateDef, narrative: str) -> bytes:
    unavailable = template.label("unavailable", "not available")
    not_applicable = template.label("not_applicable", "not applicable")
    workbook = Workbook()
    names: dict[str, str] = {}
    default = workbook.active
    builders = {
        "Summary": lambda ws: _summary(ws, snapshot, template, narrative, names, unavailable, not_applicable),
        "Issue Details": lambda ws: _issue(ws, snapshot, names, unavailable, not_applicable),
        "Extracted Data": lambda ws: _extracted(ws, snapshot, unavailable, not_applicable),
        "Financials": lambda ws: _financials(ws, snapshot, names, unavailable, not_applicable),
        "Valuation and Peers": lambda ws: _valuation(ws, snapshot, names, unavailable, not_applicable),
        "Anchor Analysis": lambda ws: _anchors(ws, snapshot, names, unavailable, not_applicable),
        "Limits and Headroom": lambda ws: _limits(ws, snapshot, names, unavailable, not_applicable),
        "Policy Tests": lambda ws: _policy(ws, snapshot, not_applicable),
        "Exceptions": lambda ws: _exceptions(ws, snapshot, not_applicable),
        "Sources": lambda ws: _sources(ws, snapshot, not_applicable),
        "Audit": lambda ws: _audit(ws, snapshot, not_applicable),
    }
    first = True
    created: list[tuple[str, object]] = []
    for title in template.sheets():
        if title not in builders:
            continue
        sheet = default if first else workbook.create_sheet(title)
        first = False
        sheet.title = title
        created.append((title, sheet))
    for title, sheet in created:
        if title == "Summary":
            continue
        builders[title](sheet)
        _widths(sheet)
    for title, sheet in created:
        if title != "Summary":
            continue
        builders[title](sheet)
        _widths(sheet)
    for name, attr in names.items():
        workbook.defined_names.add(DefinedName(name=name, attr_text=attr))
    workbook.properties.creator = "IPOLens"
    workbook.properties.title = f"{snapshot.issuer_name} IPO working"
    workbook.properties.created = _STAMP
    workbook.properties.modified = _STAMP
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _summary(ws, snapshot, template, narrative, names, unavailable, not_applicable) -> None:
    _headers(ws, ["Item", "Value", "Check", "Origin", "Source", "Page"])
    note = template.label("approved_note") if snapshot.approved else template.label("draft_watermark")
    _row(ws, [note, note, not_applicable, "NARRATIVE", "template", not_applicable])
    _text_row(ws, "Issuer", snapshot.issuer_name, "EXTRACTED", "deal record", not_applicable, not_applicable)
    _text_row(
        ws,
        "Issue type",
        template.issue_label(snapshot.issue_type),
        "EXTRACTED",
        "deal record",
        not_applicable,
        not_applicable,
    )
    _text_row(
        ws,
        "Reference",
        snapshot.reference_code or not_applicable,
        "EXTRACTED",
        "deal record",
        not_applicable,
        not_applicable,
    )
    _text_row(
        ws,
        "Template version",
        f"{template.code}@{template.version}",
        "NARRATIVE",
        "template",
        not_applicable,
        not_applicable,
    )
    _text_row(
        ws, "Policy version", snapshot.policy_version, "CALCULATED", "policy", not_applicable, not_applicable
    )
    _text_row(
        ws, "Deal version", snapshot.deal_version, "CALCULATED", "render", not_applicable, not_applicable
    )
    _text_row(
        ws,
        "Approval",
        "approved" if snapshot.approved else "draft",
        "CALCULATED",
        "approval",
        not_applicable,
        not_applicable,
    )
    _linked(ws, snapshot, names, "Issue size", "IssueSize", "issue_size", None, unavailable, not_applicable)
    _linked(
        ws, snapshot, names, "QIB portion", "QibPortion", "qib_portion", None, unavailable, not_applicable
    )
    _metric_link(
        ws,
        snapshot,
        names,
        "Post-issue shares",
        "PostIssueShares",
        "post_issue_shares",
        "post-issue",
        unavailable,
        not_applicable,
    )
    _metric_link(
        ws,
        snapshot,
        names,
        "P/E at the lower price",
        "PeLower",
        "pe_lower",
        None,
        unavailable,
        not_applicable,
    )
    _metric_link(
        ws,
        snapshot,
        names,
        "Revenue CAGR",
        "RevenueCagr",
        "revenue_cagr_3y",
        None,
        unavailable,
        not_applicable,
    )
    prose = narrative.strip() or template.label("no_figures")
    _row(ws, ["Executive summary", prose, not_applicable, "NARRATIVE", "ic note", not_applicable])


def _issue(ws, snapshot, names, unavailable, not_applicable) -> None:
    _headers(ws, ["Field", "Period", "Value", "Check", "Origin", "Unit", "Source", "Page"])
    for name in _ISSUE_FIELDS:
        fact = _one(snapshot, name)
        defined = _ISSUE_NAMES.get(name)
        _fact_row(ws, snapshot, names, name, fact, defined, unavailable, not_applicable)


def _extracted(ws, snapshot, unavailable, not_applicable) -> None:
    del unavailable
    _headers(
        ws,
        [
            "Field",
            "Value",
            "Unit",
            "Period",
            "Entity",
            "Source file",
            "Page or section",
            "Quote",
            "Confidence",
            "Validation status",
            "Origin",
        ],
    )
    if not snapshot.facts:
        _row(
            ws,
            [
                "not available",
                "not available",
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                "missing",
                "EXTRACTED",
            ],
        )
        return
    for fact in snapshot.facts:
        _row(
            ws,
            [
                fact.name,
                _shown(fact, "not available"),
                fact.unit or not_applicable,
                fact.period or not_applicable,
                fact.entity or not_applicable,
                fact.source_file,
                fact.page,
                fact.quote,
                fact.confidence,
                fact.validation_status,
                "EXTRACTED",
            ],
        )


def _financials(ws, snapshot, names, unavailable, not_applicable) -> None:
    _headers(ws, ["Metric", "Period", "Value", "Check", "Origin", "Unit", "Source", "Page"])
    years = _years(snapshot)
    for name in _FINANCIALS:
        for year in years:
            fact = snapshot.fact(name, year)
            defined = f"{_camel(name)}_{year}"
            row = _fact_row(
                ws,
                snapshot,
                names,
                name,
                fact,
                defined if fact and fact.numeric is not None else None,
                unavailable,
                not_applicable,
                period=year,
            )
            del row
        if not years:
            _missing_metric(ws, name, not_applicable, unavailable, not_applicable)
    latest = years[-1] if years else None
    oldest = years[0] if len(years) >= 3 else None
    for formula_id, label, left, right, expr in (
        ("ebitda_margin", "EBITDA margin", "ebitda", "revenue", "{left}/{right}*100"),
        ("pat_margin", "PAT margin", "pat", "revenue", "{left}/{right}*100"),
        ("ronw", "Return on net worth", "pat", "net_worth", "{left}/{right}*100"),
        ("roce", "Return on capital employed", "ebit", None, "{left}/({nw}+{borrow})*100"),
        ("debt_equity", "Debt to equity", "total_borrowings", "net_worth", "{left}/{right}"),
    ):
        for year in years:
            metric = snapshot.metric(formula_id, year)
            _ratio_row(ws, names, label, year, metric, left, right, expr, unavailable, not_applicable)
    if oldest and latest:
        for formula_id, label, field in (
            ("revenue_cagr_3y", "Revenue CAGR", "revenue"),
            ("pat_cagr_3y", "PAT CAGR", "pat"),
        ):
            metric = snapshot.metric(formula_id, f"{oldest}-{latest}")
            period = f"{oldest}-{latest}"
            if metric and metric.status == "none" and metric.numeric is not None:
                formula = f"=(({_ref(field, latest)}/{_ref(field, oldest)})^(1/2)-1)*100"
                defined = "RevenueCagr" if formula_id.startswith("revenue") else "PatCagr"
                _formula_row(
                    ws,
                    names,
                    label,
                    period,
                    formula,
                    metric,
                    "percent",
                    "calculation",
                    not_applicable,
                    defined,
                )
            else:
                _missing_metric(ws, label, period, unavailable, not_applicable)


def _valuation(ws, snapshot, names, unavailable, not_applicable) -> None:
    _headers(ws, ["Metric", "Period", "Value", "Check", "Origin", "Unit", "Source", "Page"])
    shares = snapshot.metric("post_issue_shares", "post-issue")
    if shares and shares.status == "none" and "PreIssueShares" in names and "FreshIssueShares" in names:
        _formula_row(
            ws,
            names,
            "Post-issue shares",
            "post-issue",
            "=PreIssueShares+FreshIssueShares",
            shares,
            "shares",
            "calculation",
            not_applicable,
            "PostIssueShares",
        )
    else:
        _missing_metric(ws, "Post-issue shares", "post-issue", unavailable, not_applicable)
    latest = _years(snapshot)
    year = latest[-1] if latest else None
    if year and "PostIssueShares" in names and "PriceLower" in names:
        lower = snapshot.metric("post_issue_mcap_lower", "post-issue")
        _maybe(
            ws,
            names,
            "Market cap at the lower price",
            "post-issue",
            "=PriceLower*PostIssueShares",
            lower,
            "INR",
            "McapLower",
            unavailable,
            not_applicable,
        )
    else:
        _missing_metric(ws, "Market cap at the lower price", "post-issue", unavailable, not_applicable)
    if year and "PostIssueShares" in names and "PriceUpper" in names:
        upper = snapshot.metric("post_issue_mcap_upper", "post-issue")
        _maybe(
            ws,
            names,
            "Market cap at the upper price",
            "post-issue",
            "=PriceUpper*PostIssueShares",
            upper,
            "INR",
            "McapUpper",
            unavailable,
            not_applicable,
        )
    else:
        _missing_metric(ws, "Market cap at the upper price", "post-issue", unavailable, not_applicable)
    pat = f"Pat_{year}" if year else ""
    if year and pat in names and "PostIssueShares" in names and "PriceLower" in names:
        pe = snapshot.metric("pe_lower", year)
        _maybe(
            ws,
            names,
            "P/E at the lower price",
            year,
            f"=PriceLower/({pat}/PostIssueShares)",
            pe,
            "ratio",
            "PeLower",
            unavailable,
            not_applicable,
        )
        pe_upper = snapshot.metric("pe_upper", year)
        _maybe(
            ws,
            names,
            "P/E at the upper price",
            year,
            f"=PriceUpper/({pat}/PostIssueShares)",
            pe_upper,
            "ratio",
            "PeUpper",
            unavailable,
            not_applicable,
        )
    borrowings = f"TotalBorrowings_{year}" if year else ""
    cash = f"Cash_{year}" if year else ""
    ebitda = f"Ebitda_{year}" if year else ""
    net_worth = f"NetWorth_{year}" if year else ""
    if year and all(name in names for name in ("McapLower", borrowings, cash, ebitda)):
        ev = snapshot.metric("ev_ebitda_lower", year)
        formula = f"=(McapLower+{borrowings}-{cash})/{ebitda}"
        _maybe(
            ws,
            names,
            "EV/EBITDA at the lower price",
            year,
            formula,
            ev,
            "ratio",
            "EvEbitdaLower",
            unavailable,
            not_applicable,
        )
    if year and "McapLower" in names and net_worth in names:
        pb = snapshot.metric("pb_lower", year)
        _maybe(
            ws,
            names,
            "P/B at the lower price",
            year,
            f"=McapLower/{net_worth}",
            pb,
            "ratio",
            "PbLower",
            unavailable,
            not_applicable,
        )
    _peers(ws, snapshot, names, year, unavailable, not_applicable)


def _peers(ws, snapshot, names, year, unavailable, not_applicable) -> None:
    peers = sorted({fact.entity for fact in snapshot.facts_named("peer_pe") if fact.entity})
    if not peers:
        _missing_metric(ws, "Peer P/E median", "peers", unavailable, not_applicable)
        return
    first = ws.max_row + 1
    for entity in peers:
        pe = snapshot.fact("peer_pe", entity=entity)
        _row(
            ws,
            [
                f"Peer {entity}",
                "peers",
                _shown(pe, unavailable) if pe else unavailable,
                not_applicable,
                "EXTRACTED",
                "ratio",
                pe.source_file if pe else not_applicable,
                pe.page if pe else not_applicable,
            ],
        )
    last = first + len(peers) - 1
    names["PeerPE"] = f"'{ws.title}'!$C${first}:$C${last}"
    for entity in peers:
        ev = snapshot.fact("peer_ev_ebitda", entity=entity)
        pb = snapshot.fact("peer_pb", entity=entity)
        if ev:
            _row(
                ws,
                [
                    f"Peer {entity} EV/EBITDA",
                    "peers",
                    _shown(ev, unavailable),
                    not_applicable,
                    "EXTRACTED",
                    "ratio",
                    ev.source_file,
                    ev.page,
                ],
            )
        if pb:
            _row(
                ws,
                [
                    f"Peer {entity} P/B",
                    "peers",
                    _shown(pb, unavailable),
                    not_applicable,
                    "EXTRACTED",
                    "ratio",
                    pb.source_file,
                    pb.page,
                ],
            )
    median = snapshot.metric("peer_pe_median", "peers")
    _maybe(
        ws,
        names,
        "Peer P/E median",
        "peers",
        "=MEDIAN(PeerPE)",
        median,
        "ratio",
        "PeerPeMedian",
        unavailable,
        not_applicable,
    )
    premium = snapshot.metric("pe_premium_to_peer_median_lower", year) if year else None
    if year and "PeLower" in names and "PeerPeMedian" in names:
        _maybe(
            ws,
            names,
            "P/E premium to the peer median",
            year,
            "=(PeLower/PeerPeMedian-1)*100",
            premium,
            "percent",
            "PePremiumLower",
            unavailable,
            not_applicable,
        )


def _anchors(ws, snapshot, names, unavailable, not_applicable) -> None:
    _headers(ws, ["Anchor", "Category", "Shares", "Amount", "Lock-in", "Origin", "Source", "Page"])
    amounts = [
        fact
        for fact in snapshot.facts_named("anchor_amount")
        if fact.validation_status == "valid" and fact.entity
    ]
    amounts.sort(key=lambda fact: fact.numeric or Decimal(0), reverse=True)
    first = ws.max_row + 1
    for fact in amounts:
        category = snapshot.fact("anchor_category", entity=fact.entity)
        shares = snapshot.fact("anchor_shares", entity=fact.entity)
        lock = snapshot.fact("anchor_lock_in", entity=fact.entity)
        _row(
            ws,
            [
                fact.entity,
                category.text if category and category.text else unavailable,
                _shown(shares, unavailable) if shares else unavailable,
                _shown(fact, unavailable),
                lock.text if lock and lock.text else not_applicable,
                "EXTRACTED",
                fact.source_file,
                fact.page,
            ],
        )
    if not amounts:
        _row(
            ws,
            [
                unavailable,
                unavailable,
                unavailable,
                unavailable,
                not_applicable,
                "EXTRACTED",
                not_applicable,
                not_applicable,
            ],
        )
        _missing_metric(ws, "Anchor total", "anchor", unavailable, not_applicable)
        return
    last = first + len(amounts) - 1
    names["AnchorShares"] = f"'{ws.title}'!$C${first}:$C${last}"
    names["AnchorAmounts"] = f"'{ws.title}'!$D${first}:$D${last}"
    names["AnchorCategories"] = f"'{ws.title}'!$B${first}:$B${last}"
    total = snapshot.metric("anchor_total_amount", "anchor")
    _maybe(
        ws,
        names,
        "Anchor total amount",
        "anchor",
        "=SUM(AnchorAmounts)",
        total,
        "INR",
        "AnchorTotal",
        unavailable,
        not_applicable,
    )
    shares_total = snapshot.metric("anchor_total_shares", "anchor")
    _maybe(
        ws,
        names,
        "Anchor total shares",
        "anchor",
        "=SUM(AnchorShares)",
        shares_total,
        "shares",
        "AnchorSharesTotal",
        unavailable,
        not_applicable,
    )
    portion = snapshot.metric("anchor_portion_of_issue_pct", "anchor")
    if "IssueSize" in names and "AnchorTotal" in names:
        _maybe(
            ws,
            names,
            "Anchor portion of the issue",
            "anchor",
            "=AnchorTotal/IssueSize*100",
            portion,
            "percent",
            "AnchorIssuePct",
            unavailable,
            not_applicable,
        )
    else:
        _missing_metric(ws, "Anchor portion of the issue", "anchor", unavailable, not_applicable)
    qib = snapshot.metric("anchor_portion_of_qib_pct", "anchor")
    if "QibPortion" in names and "AnchorTotal" in names:
        _maybe(
            ws,
            names,
            "Anchor portion of QIB",
            "anchor",
            "=AnchorTotal/QibPortion*100",
            qib,
            "percent",
            "AnchorQibPct",
            unavailable,
            not_applicable,
        )
    else:
        _missing_metric(ws, "Anchor portion of QIB", "anchor", unavailable, not_applicable)
    _concentration(ws, snapshot, names, len(amounts), unavailable, not_applicable)
    categories = sorted(
        {(fact.text or "").strip() for fact in snapshot.facts_named("anchor_category") if fact.text}
    )
    for label in categories:
        metric = snapshot.metric("anchor_category_mix", label[:40])
        if "AnchorTotal" not in names:
            _missing_metric(ws, f"Category mix {label}", label[:40], unavailable, not_applicable)
            continue
        safe = label.replace('"', "")
        formula = f'=SUMIF(AnchorCategories,"{safe}",AnchorAmounts)/AnchorTotal*100'
        _maybe(
            ws,
            names,
            f"Category mix {label}",
            label[:40],
            formula,
            metric,
            "percent",
            None,
            unavailable,
            not_applicable,
        )
    note = _one(snapshot, "anchor_lock_in_note")
    _row(
        ws,
        [
            "Lock-in note",
            note.text if note and note.text else not_applicable,
            not_applicable,
            not_applicable,
            not_applicable,
            "EXTRACTED",
            note.source_file if note else not_applicable,
            note.page if note else not_applicable,
        ],
    )


def _concentration(ws, snapshot, names, count, unavailable, not_applicable) -> None:
    for formula_id, label, take, defined in (
        ("anchor_top5_concentration_pct", "Top 5 anchor concentration", 5, "AnchorTop5"),
        ("anchor_top10_concentration_pct", "Top 10 anchor concentration", 10, "AnchorTop10"),
    ):
        metric = snapshot.metric(formula_id, "anchor")
        if "AnchorTotal" not in names:
            _missing_metric(ws, label, "anchor", unavailable, not_applicable)
            continue
        if count >= take:
            parts = "+".join(f"LARGE(AnchorAmounts,{index})" for index in range(1, take + 1))
            formula = f"=({parts})/AnchorTotal*100"
        else:
            formula = "=SUM(AnchorAmounts)/AnchorTotal*100"
        _maybe(ws, names, label, "anchor", formula, metric, "percent", defined, unavailable, not_applicable)


def _limits(ws, snapshot, names, unavailable, not_applicable) -> None:
    _headers(ws, ["Metric", "Period", "Value", "Check", "Origin", "Unit", "Source", "Page"])
    proposed = _input(snapshot, "proposed_allocation")
    _input_row(ws, names, "Proposed allocation", proposed, "ProposedAllocation", unavailable, not_applicable)
    for rule, limit_name, used_name, prefix in _LIMITS:
        limit = _input(snapshot, limit_name)
        used = _input(snapshot, used_name)
        _input_row(ws, names, limit_name, limit, f"{prefix}Limit", unavailable, not_applicable)
        _input_row(ws, names, used_name, used, f"{prefix}Used", unavailable, not_applicable)
        check = next((item for item in snapshot.checks if item.rule_code == rule), None)
        headroom = _detail(check, "headroom") if check else None
        utilisation = _detail(check, "utilisation_pct") if check else None
        if (
            headroom is not None
            and f"{prefix}Limit" in names
            and f"{prefix}Used" in names
            and "ProposedAllocation" in names
        ):
            _check_formula(
                ws,
                f"{prefix} headroom",
                f"={prefix}Limit-{prefix}Used-ProposedAllocation",
                headroom,
                "INR",
                not_applicable,
            )
        else:
            _missing_metric(ws, f"{prefix} headroom", rule, unavailable, not_applicable)
        if (
            utilisation is not None
            and f"{prefix}Limit" in names
            and f"{prefix}Used" in names
            and "ProposedAllocation" in names
        ):
            _check_formula(
                ws,
                f"{prefix} utilisation",
                f"=({prefix}Used+ProposedAllocation)/{prefix}Limit*100",
                utilisation,
                "percent",
                not_applicable,
            )
        else:
            _missing_metric(ws, f"{prefix} utilisation", rule, unavailable, not_applicable)


def _policy(ws, snapshot, not_applicable) -> None:
    _headers(ws, ["Rule", "Clause", "Threshold", "Actual", "Status", "Reviewer note", "Origin"])
    if not snapshot.checks:
        _row(
            ws,
            [
                not_applicable,
                not_applicable,
                not_applicable,
                "not available",
                "not available",
                not_applicable,
                "CALCULATED",
            ],
        )
        return
    for check in snapshot.checks:
        actual = check.actual_text or (
            _num(check.actual_numeric) if check.actual_numeric is not None else "not available"
        )
        _row(
            ws,
            [
                check.rule_code,
                check.clause or not_applicable,
                check.threshold or not_applicable,
                actual,
                check.status,
                check.reviewer_note or not_applicable,
                "CALCULATED",
            ],
        )


def _exceptions(ws, snapshot, not_applicable) -> None:
    _headers(ws, ["Kind", "Severity", "Status", "Summary", "Rationale", "Origin"])
    if not snapshot.exceptions:
        _row(
            ws,
            [
                not_applicable,
                not_applicable,
                "not applicable",
                "not applicable",
                not_applicable,
                "CALCULATED",
            ],
        )
        return
    for item in snapshot.exceptions:
        _row(
            ws,
            [
                item.kind,
                item.severity,
                item.status,
                item.summary,
                item.rationale or not_applicable,
                "CALCULATED",
            ],
        )


def _sources(ws, snapshot, not_applicable) -> None:
    _headers(ws, ["File", "Type", "Version", "Rank", "Captured at", "Current", "SHA-256", "Origin"])
    if not snapshot.sources:
        _row(
            ws,
            [
                "not available",
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                not_applicable,
                "EXTRACTED",
            ],
        )
        return
    for source in snapshot.sources:
        _row(
            ws,
            [
                source.filename,
                source.document_type,
                source.version,
                source.source_rank,
                source.captured_at or not_applicable,
                "yes" if source.is_current else "no",
                source.sha256,
                "EXTRACTED",
            ],
        )


def _audit(ws, snapshot, not_applicable) -> None:
    _headers(ws, ["Action", "Actor", "When", "Entity", "Reason", "Origin"])
    if not snapshot.audit:
        _row(
            ws, [not_applicable, not_applicable, not_applicable, not_applicable, not_applicable, "CALCULATED"]
        )
        return
    for event in snapshot.audit:
        _row(
            ws,
            [
                event.action,
                event.actor,
                event.occurred_at,
                event.entity_type,
                event.reason or not_applicable,
                "CALCULATED",
            ],
        )


def _headers(ws, titles: list[str]) -> None:
    for col, title in enumerate(titles, start=1):
        cell = ws.cell(1, col, title)
        cell.fill = _HEADER
        cell.font = _HEADER_FONT
        cell.alignment = _WRAP
    ws.auto_filter.ref = f"A1:{get_column_letter(len(titles))}1"
    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = False


def _row(ws, values: list) -> int:
    row = ws.max_row + 1
    for col, value in enumerate(values, start=1):
        cell = ws.cell(row, col, _cell_value(value))
        cell.alignment = _WRAP
    return row


def _text_row(ws, item, value, origin, source, page, check) -> None:
    _row(ws, [item, value, check, origin, source, page])


def _fact_row(
    ws,
    snapshot,
    names,
    name,
    fact: FactView | None,
    defined: str | None,
    unavailable,
    not_applicable,
    period: str | None = None,
) -> int:
    del snapshot
    shown_period = period if period is not None else (fact.period if fact and fact.period else not_applicable)
    if fact is None:
        return _row(
            ws,
            [
                name,
                shown_period,
                unavailable,
                not_applicable,
                "EXTRACTED",
                not_applicable,
                not_applicable,
                not_applicable,
            ],
        )
    value = _shown(fact, unavailable)
    row = _row(
        ws,
        [
            name,
            shown_period,
            value,
            not_applicable,
            "EXTRACTED",
            fact.unit or not_applicable,
            fact.source_file,
            fact.page,
        ],
    )
    if defined and fact.numeric is not None and not isinstance(value, str):
        names[defined] = f"'{ws.title}'!$C${row}"
    return row


def _formula_row(
    ws, names, label, period, formula, metric: MetricView, unit, source, page, defined: str | None
) -> int:
    row = _row(ws, [label, period, formula, format(metric.numeric, "f"), "CALCULATED", unit, source, page])
    if defined:
        names[defined] = f"'{ws.title}'!$C${row}"
    return row


def _maybe(ws, names, label, period, formula, metric, unit, defined, unavailable, not_applicable) -> None:
    if metric is not None and metric.status == "none" and metric.numeric is not None:
        _formula_row(ws, names, label, period, formula, metric, unit, "calculation", not_applicable, defined)
        return
    _missing_metric(ws, label, period, unavailable, not_applicable)


def _missing_metric(ws, label, period, unavailable, not_applicable) -> None:
    _row(
        ws,
        [
            label,
            period,
            unavailable,
            not_applicable,
            "CALCULATED",
            not_applicable,
            not_applicable,
            not_applicable,
        ],
    )


def _ratio_row(ws, names, label, year, metric, left, right, expr, unavailable, not_applicable) -> None:
    left_name = f"{_camel(left)}_{year}" if left else ""
    right_name = f"{_camel(right)}_{year}" if right else ""
    ready = (
        metric is not None and metric.status == "none" and metric.numeric is not None and left_name in names
    )
    if right and right_name not in names:
        ready = False
    if expr.startswith("{left}/({nw}"):
        ready = ready and f"NetWorth_{year}" in names and f"TotalBorrowings_{year}" in names
    if not ready:
        _missing_metric(ws, label, year, unavailable, not_applicable)
        return
    formula = "=" + expr.format(
        left=left_name,
        right=right_name,
        nw=f"NetWorth_{year}",
        borrow=f"TotalBorrowings_{year}",
    )
    _formula_row(
        ws, names, label, year, formula, metric, metric.unit or "percent", "calculation", not_applicable, None
    )


def _input_row(ws, names, label, item, defined, unavailable, not_applicable) -> None:
    if item is None or item.numeric is None:
        _row(
            ws,
            [
                label,
                not_applicable,
                unavailable,
                not_applicable,
                "EXTRACTED",
                not_applicable,
                "deal input",
                not_applicable,
            ],
        )
        return
    value = _number(item.numeric)
    row = _row(
        ws,
        [
            label,
            not_applicable,
            value,
            not_applicable,
            "EXTRACTED",
            item.unit or "INR",
            "deal input",
            not_applicable,
        ],
    )
    if not isinstance(value, str):
        names[defined] = f"'{ws.title}'!$C${row}"


def _check_formula(ws, label, formula, check: Decimal, unit, not_applicable) -> None:
    _row(
        ws, [label, not_applicable, formula, format(check, "f"), "CALCULATED", unit, "policy", not_applicable]
    )


def _linked(ws, snapshot, names, label, defined, field, period, unavailable, not_applicable) -> None:
    if defined not in names:
        _row(ws, [label, unavailable, not_applicable, "EXTRACTED", not_applicable, not_applicable])
        return
    fact = snapshot.fact(field, period) if period else _one(snapshot, field)
    metric_text = not_applicable
    _row(
        ws,
        [
            label,
            f"={defined}",
            metric_text if fact is None or fact.numeric is None else format(fact.numeric, "f"),
            "EXTRACTED",
            fact.source_file if fact else not_applicable,
            fact.page if fact else not_applicable,
        ],
    )


def _metric_link(
    ws, snapshot, names, label, defined, formula_id, period, unavailable, not_applicable
) -> None:
    metric = snapshot.metric(formula_id, period)
    if defined not in names or metric is None or metric.numeric is None:
        _row(ws, [label, unavailable, not_applicable, "CALCULATED", "calculation", not_applicable])
        return
    _row(ws, [label, f"={defined}", format(metric.numeric, "f"), "CALCULATED", "calculation", not_applicable])


def _one(snapshot: WorkingSnapshot, name: str) -> FactView | None:
    rows = [fact for fact in snapshot.facts_named(name) if fact.validation_status == "valid"]
    if len(rows) != 1:
        return None
    return rows[0]


def _input(snapshot: WorkingSnapshot, name: str):
    rows = [item for item in snapshot.inputs if item.name == name]
    if len(rows) != 1:
        return None
    return rows[0]


def _years(snapshot: WorkingSnapshot) -> list[str]:
    found = {
        fact.period
        for fact in snapshot.facts
        if fact.period and fact.period.startswith("FY") and fact.period[2:].isdigit()
    }
    return sorted(found)


def _shown(fact: FactView | None, unavailable: str):
    if fact is None:
        return unavailable
    if fact.numeric is not None:
        return _number(fact.numeric)
    if fact.text:
        return fact.text
    return unavailable


def _number(value: Decimal):
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def _num(value: Decimal | None) -> str:
    if value is None:
        return ""
    return format(value, "f")


def _cell_value(value):
    if value is None or value == "":
        return "not available"
    return value


def _detail(check, key: str) -> Decimal | None:
    if check is None:
        return None
    raw = (check.details or {}).get(key)
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except Exception:
        return None


def _camel(name: str) -> str:
    parts = name.replace(" ", "_").split("_")
    return "".join(part[:1].upper() + part[1:] for part in parts if part)


def _ref(field: str, year: str) -> str:
    return f"{_camel(field)}_{year}"


def _widths(ws) -> None:
    for col in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(col)].width = 28
