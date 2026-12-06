"""Workbook, IC note, render versions, and superseded exceptions."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import UUID

from docx import Document
from openpyxl import load_workbook
from sqlalchemy import select

from ipolens.config import get_settings
from ipolens.excel_formula import evaluate_formula
from ipolens.exceptions_flow import mark_superseded
from ipolens.jobs import run_once
from ipolens.models import AuditEvent, ExceptionReport, Job
from ipolens.money import quantize
from ipolens.sample_pdf import make_text_pdf
from ipolens.sample_prospectus import rhp_pages
from tests.helpers import auth_headers, deal_body

_ROOT = Path(__file__).resolve().parents[1]
_SECTIONS = (
    "Executive Summary",
    "Company and Industry Profile",
    "Issue Details",
    "Financial Analysis",
    "Strengths",
    "Risks",
    "Valuation",
    "Anchor Assessment",
    "Compliance Status",
    "Recommendation",
)
_SHEETS = (
    "Summary",
    "Issue Details",
    "Extracted Data",
    "Financials",
    "Valuation and Peers",
    "Anchor Analysis",
    "Limits and Headroom",
    "Policy Tests",
    "Exceptions",
    "Sources",
    "Audit",
)


def _drain(limit: int = 16) -> list[str]:
    outcomes: list[str] = []
    for _ in range(limit):
        result = run_once(get_settings(), worker_id="pytest-outputs")
        outcomes.append(result.outcome)
        if result.outcome == "idle":
            return outcomes
    raise AssertionError(outcomes)


def _deal(client) -> str:
    response = client.post("/v1/deals", json=deal_body(), headers=auth_headers("analyst"))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload_pdf(client, deal_id: str, pages: list[str], document_type: str = "rhp", **fields):
    data = {"document_type": document_type, "source_owner": "Issuer"}
    data.update(fields)
    return client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers("analyst"),
        files={"file": ("prospectus.pdf", make_text_pdf(pages), "application/pdf")},
        data=data,
    )


def _inputs(client, deal_id: str) -> None:
    values = {
        "proposed_allocation": "10",
        "existing_group_exposure": "0",
        "existing_industry_exposure": "0",
        "allotment_price": "320",
        "issuer_limit": "100",
        "issuer_used": "40",
        "annual_limit": "500",
        "annual_used": "50",
        "exposure_limit": "200",
        "exposure_used": "10",
    }
    for name, value in values.items():
        scale = "unit" if name == "allotment_price" else "crore"
        response = client.post(
            f"/v1/deals/{deal_id}/inputs",
            headers=auth_headers("analyst"),
            json={"name": name, "value": value, "scale": scale, "reason": "recorded for the working"},
        )
        assert response.status_code == 201, response.text


def _outputs(client, deal_id: str) -> list[dict]:
    response = client.get(f"/v1/deals/{deal_id}/outputs", headers=auth_headers("reviewer"))
    assert response.status_code == 200, response.text
    return response.json()


def _download(client, output_id: str) -> bytes:
    response = client.get(f"/v1/outputs/{output_id}/download", headers=auth_headers("approver"))
    assert response.status_code == 200, response.text
    return response.content


def _parity(data: bytes) -> int:
    workbook = load_workbook(BytesIO(data))
    checked = 0
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if not isinstance(cell.value, str) or not cell.value.startswith("="):
                    continue
                neighbour = sheet.cell(cell.row, cell.column + 1).value
                assert isinstance(neighbour, str), (sheet.title, cell.coordinate, neighbour)
                expected = Decimal(neighbour)
                actual = evaluate_formula(workbook, sheet.title, cell.value)
                assert quantize(actual) == quantize(expected), (
                    sheet.title,
                    cell.coordinate,
                    cell.value,
                    actual,
                    expected,
                )
                checked += 1
    assert checked >= 8
    return checked


def test_workbook_formulas_match_the_engine_and_the_note_is_populated(client):
    deal_id = _deal(client)
    assert _upload_pdf(client, deal_id, rhp_pages()).status_code == 201
    anchor = (_ROOT / "samples" / "northwind-anchors.csv").read_bytes()
    uploaded = client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers("analyst"),
        files={"file": ("northwind-anchors.csv", anchor, "text/csv")},
        data={"document_type": "anchor", "source_owner": "Exchange"},
    )
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["document"]["content_type"] == "text/csv"
    assert _drain()[-1] == "idle"
    _inputs(client, deal_id)
    assert _drain()[-1] == "idle"

    denied = client.post(f"/v1/deals/{deal_id}/renders", headers=auth_headers("reviewer"))
    assert denied.status_code == 403
    outputs = _outputs(client, deal_id)
    workings = [item for item in outputs if item["kind"] == "ipo_working"]
    notes = [item for item in outputs if item["kind"] == "ic_note"]
    pdfs = [item for item in outputs if item["kind"] == "ic_note_pdf"]
    assert workings
    workings.sort(key=lambda item: item["version"])
    notes.sort(key=lambda item: item["version"])
    pdfs.sort(key=lambda item: item["version"])
    latest = workings[-1]
    assert latest["status"] == "draft"
    assert latest["template_version"] == "1"
    assert latest["policy_version"] == "sample_institutional@1"
    workbook = load_workbook(BytesIO(_download(client, latest["id"])))
    assert tuple(workbook.sheetnames) == _SHEETS
    summary = workbook["Summary"]["A2"].value
    assert isinstance(summary, str) and "DRAFT" in summary
    _parity(_download(client, latest["id"]))

    document = Document(BytesIO(_download(client, notes[-1]["id"])))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name == "Heading 1"]
    assert headings == list(_SECTIONS)
    recommendation = document.paragraphs
    blank = [paragraph.text for paragraph in recommendation if paragraph.text == ""]
    assert blank
    assert any("does not recommend" in paragraph.text for paragraph in document.paragraphs)
    pdf = _download(client, pdfs[-1]["id"])
    assert pdf.startswith(b"%PDF")

    sections = client.get(
        f"/v1/deals/{deal_id}/ic-note-sections",
        headers=auth_headers("analyst"),
        params={"output_id": notes[-1]["id"]},
    )
    assert sections.status_code == 200, sections.text
    rows = sections.json()
    assert {row["section_name"] for row in rows} == set(_SECTIONS)
    populated = [row for row in rows if row["verified_facts"] or row["calculated_facts"]]
    assert len(populated) >= 9
    rec = next(row for row in rows if row["section_name"] == "Recommendation")
    assert rec["verified_facts"] == []
    assert "does not recommend" in rec["narrative"]
    assert rec["narrative_origin"] == "system"
    assert any(row["narrative_origin"] == "ai" for row in rows)

    calcs = client.get(f"/v1/deals/{deal_id}/calculations", headers=auth_headers("reviewer")).json()
    by_key = {(item["formula_id"], item["period"]): item["result_numeric"] for item in calcs}
    assert by_key[("anchor_top5_concentration_pct", "anchor")] == "68.783069"
    assert by_key[("anchor_portion_of_issue_pct", "anchor")] == "25.200000"
    names = client.get(f"/v1/deals/{deal_id}/fields", headers=auth_headers("reviewer")).json()
    anchors = [row["value_text"] for row in names if row["field_name"] == "anchor_name"]
    assert "Harbour Mutual Fund" in anchors

    timings = client.get(f"/v1/deals/{deal_id}/timings", headers=auth_headers("reviewer"))
    assert timings.status_code == 200, timings.text
    body = timings.json()
    assert body["time_to_first_draft_ms"] is not None
    assert {row["stage"] for row in body["stages"]} >= {"ingest", "extract", "calc", "policy", "render"}

    if os.environ.get("IPOLENS_WRITE_SAMPLES") == "1":
        samples = _ROOT / "samples"
        (samples / "northwind-ipo-working.xlsx").write_bytes(_download(client, latest["id"]))
        (samples / "northwind-ic-note.docx").write_bytes(_download(client, notes[-1]["id"]))
        (samples / "northwind-ic-note.pdf").write_bytes(pdf)


def test_render_is_idempotent_and_a_correction_keeps_the_old_version(client, db):
    deal_id = _deal(client)
    assert _upload_pdf(client, deal_id, rhp_pages()).status_code == 201
    assert _drain()[-1] == "idle"
    before = [item for item in _outputs(client, deal_id) if item["kind"] == "ipo_working"]
    assert len(before) == 1
    again = client.post(f"/v1/deals/{deal_id}/renders", headers=auth_headers("analyst"))
    assert again.status_code == 202, again.text
    assert _drain()[-1] == "idle"
    same = [item for item in _outputs(client, deal_id) if item["kind"] == "ipo_working"]
    assert [item["version"] for item in same] == [1]
    assert same[0]["id"] == before[0]["id"]

    fields = client.get(f"/v1/deals/{deal_id}/fields", headers=auth_headers("reviewer")).json()
    original = next(row for row in fields if row["field_name"] == "listing_exchanges")
    corrected = client.post(
        f"/v1/deals/{deal_id}/fields/{original['id']}/corrections",
        headers=auth_headers("reviewer"),
        json={"reason": "the line names both exchanges", "value_text": "NSE and BSE"},
    )
    assert corrected.status_code == 201, corrected.text
    db.expire_all()
    queued = db.scalars(select(Job).where(Job.deal_id == UUID(deal_id), Job.status == "queued")).all()
    assert {job.kind for job in queued} == {"calculate"}
    assert _drain()[-1] == "idle"
    versions = [item for item in _outputs(client, deal_id) if item["kind"] == "ipo_working"]
    assert sorted(item["version"] for item in versions) == [1, 2]
    older = next(item for item in versions if item["version"] == 1)
    newer = next(item for item in versions if item["version"] == 2)
    assert older["status"] == "superseded"
    assert newer["status"] == "draft"
    assert _download(client, older["id"])[:2] == b"PK"
    assert _download(client, newer["id"])[:2] == b"PK"
    assert older["sha256"] != newer["sha256"]


def test_a_public_snapshot_uses_captured_at_and_a_later_one_supersedes_stale(client, db):
    deal_id = _deal(client)
    old = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    stale = client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers("analyst"),
        files={"file": ("issue.csv", b"Subscription: 1.50 times\n", "text/csv")},
        data={"document_type": "public_snapshot", "captured_at": old, "source_owner": "Exchange"},
    )
    assert stale.status_code == 201, stale.text
    assert stale.json()["document"]["captured_at"].startswith(old[:19])
    assert _drain()[-1] == "idle"
    report = client.get(f"/v1/deals/{deal_id}/exceptions", headers=auth_headers("reviewer")).json()
    opened = [item for item in report if item["kind"] == "stale_market" and item["status"] == "open"]
    assert len(opened) == 1
    fresh = datetime.now(UTC).isoformat()
    current = client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers("analyst"),
        files={"file": ("issue-now.csv", b"Subscription: 2.10 times\n", "text/csv")},
        data={"document_type": "public_snapshot", "captured_at": fresh, "source_owner": "Exchange"},
    )
    assert current.status_code == 201, current.text
    assert _drain()[-1] == "idle"
    report = client.get(f"/v1/deals/{deal_id}/exceptions", headers=auth_headers("reviewer")).json()
    stale_rows = [item for item in report if item["kind"] == "stale_market"]
    assert len(stale_rows) == 1
    assert stale_rows[0]["status"] == "superseded"
    stored = db.get(ExceptionReport, UUID(stale_rows[0]["id"]))
    assert stored is not None
    assert stored.resolved_by is None
    assert stored.resolution_rationale
    audit = db.scalars(
        select(AuditEvent).where(
            AuditEvent.deal_id == UUID(deal_id), AuditEvent.action == "exception.superseded"
        )
    ).all()
    assert audit


def test_mark_superseded_does_not_delete_the_row(client, db):
    deal_id = _deal(client)
    row = ExceptionReport(
        deal_id=UUID(deal_id),
        kind="stale_market",
        severity="critical",
        status="open",
        summary="snapshot is old",
        details={"dedup_key": "stale:gone"},
    )
    db.add(row)
    db.commit()
    mark_superseded(db, row, now=datetime.now(UTC), request_id="test")
    db.commit()
    kept = db.get(ExceptionReport, row.id)
    assert kept is not None
    assert kept.status == "superseded"
    assert kept.resolved_by is None
    assert kept.resolved_at is not None
    count = db.scalars(select(ExceptionReport).where(ExceptionReport.deal_id == UUID(deal_id))).all()
    assert len(count) == 1


def test_committed_sample_outputs_open():
    samples = _ROOT / "samples"
    workbook = load_workbook(samples / "northwind-ipo-working.xlsx")
    assert tuple(workbook.sheetnames) == _SHEETS
    _parity((samples / "northwind-ipo-working.xlsx").read_bytes())
    document = Document(samples / "northwind-ic-note.docx")
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name == "Heading 1"]
    assert headings == list(_SECTIONS)
    pdf = (samples / "northwind-ic-note.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    assert len(pdf) < 200_000
