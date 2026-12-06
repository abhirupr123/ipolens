"""Read an anchor allocation table from stored page text.

The page text is either the CSV as uploaded or the deterministic rendering of
a spreadsheet. Citations are offsets into that text. A quote that is not on
the page is not produced here.
"""

import csv
import re

from ipolens.extractors import PageText, _numeric_candidate, _text_candidate, iter_lines

_HEADER_ALIASES: dict[str, set[str]] = {
    "name": {"name", "anchor", "anchor investor", "anchor name", "investor"},
    "category": {"category", "category of investor", "investor category"},
    "shares": {"shares", "no. of shares", "no of shares", "equity shares"},
    "amount": {
        "amount",
        "amount allocated",
        "allocation",
        "amount (rs)",
        "amount_crore",
        "amount (rs crore)",
        "amount (inr crore)",
    },
    "lock_in": {"lock-in", "lock_in", "lock in", "lockin"},
}
_CELL_AMOUNT = re.compile(
    r"^\s*([0-9,]+(?:\.[0-9]+)?)\s*(crore|lakh|thousand|unit)?\s*$",
    re.IGNORECASE,
)


def extract_anchor_table(pages: list[PageText]) -> list:
    found = []
    for page in pages:
        found.extend(_page(page))
    return found


def _page(page: PageText) -> list:
    lines = iter_lines(page.text)
    header_at: int | None = None
    delimiter = ","
    mapping: dict[str, int] = {}
    amount_scale = "unit"
    for index, (_start, _end, line) in enumerate(lines):
        for candidate in ("|", ","):
            cells = _split(line, candidate)
            mapped = _header_map(cells)
            if mapped is None or "name" not in mapped or "amount" not in mapped:
                continue
            header_at = index
            delimiter = candidate
            mapping = mapped
            amount_scale = _scale_from_header(cells[mapped["amount"]])
            break
        if header_at is not None:
            break
    if header_at is None:
        return []
    found = []
    for start, end, line in lines[header_at + 1 :]:
        if not line.strip():
            break
        cells = _split(line, delimiter)
        name = _cell(cells, mapping.get("name"))
        if not name or name.lower() in _HEADER_ALIASES["name"]:
            continue
        entity = name.replace("|", "/")[:200]
        quote = line
        found.append(
            _text_candidate(
                "anchor_name",
                None,
                entity,
                entity,
                "text",
                page.page_number,
                start,
                end,
                quote,
                "table",
            )
        )
        category = _cell(cells, mapping.get("category"))
        if category:
            found.append(
                _text_candidate(
                    "anchor_category",
                    None,
                    entity,
                    category[:200],
                    "text",
                    page.page_number,
                    start,
                    end,
                    quote,
                    "table",
                )
            )
        shares = _cell(cells, mapping.get("shares"))
        if shares:
            number = _CELL_AMOUNT.match(shares)
            if number is not None:
                found.append(
                    _numeric_candidate(
                        "anchor_shares",
                        None,
                        entity,
                        number.group(1),
                        "shares",
                        "shares",
                        page.page_number,
                        start,
                        end,
                        quote,
                        "table",
                    )
                )
        amount = _cell(cells, mapping.get("amount"))
        if amount:
            number = _CELL_AMOUNT.match(amount)
            if number is not None:
                scale = (number.group(2) or amount_scale).lower()
                found.append(
                    _numeric_candidate(
                        "anchor_amount",
                        None,
                        entity,
                        number.group(1),
                        scale,
                        "INR",
                        page.page_number,
                        start,
                        end,
                        quote,
                        "table",
                    )
                )
        lock_in = _cell(cells, mapping.get("lock_in"))
        if lock_in:
            found.append(
                _text_candidate(
                    "anchor_lock_in",
                    None,
                    entity,
                    lock_in[:500],
                    "text",
                    page.page_number,
                    start,
                    end,
                    quote,
                    "table",
                )
            )
    return found


def _split(line: str, delimiter: str) -> list[str]:
    if delimiter == "|":
        return [part.strip() for part in line.split("|")]
    try:
        return [part.strip() for part in next(csv.reader([line]))]
    except csv.Error:
        return [line.strip()]


def _header_map(cells: list[str]) -> dict[str, int] | None:
    mapped: dict[str, int] = {}
    for index, cell in enumerate(cells):
        label = cell.strip().lower()
        for key, aliases in _HEADER_ALIASES.items():
            if label in aliases and key not in mapped:
                mapped[key] = index
    if "name" in mapped and "amount" in mapped:
        return mapped
    return None


def _scale_from_header(header: str) -> str:
    text = header.lower()
    for scale in ("crore", "lakh", "thousand"):
        if scale in text:
            return scale
    return "unit"


def _cell(cells: list[str], index: int | None) -> str:
    if index is None or index >= len(cells):
        return ""
    return cells[index].strip()
