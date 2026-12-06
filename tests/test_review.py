"""Reviewer corrections, the approval gate, exports, and the sample issuer."""

from datetime import UTC, datetime, timedelta

from ipolens.config import get_settings
from ipolens.jobs import run_once
from ipolens.sample_pdf import make_text_pdf
from ipolens.sample_prospectus import conflicting_price_page, rhp_pages
from tests.helpers import auth_headers, deal_body


def _drain(limit: int = 20) -> list[str]:
    outcomes: list[str] = []
    for _ in range(limit):
        result = run_once(get_settings(), worker_id="pytest-review")
        outcomes.append(result.outcome)
        if result.outcome == "idle":
            return outcomes
    raise AssertionError(outcomes)


def _deal(client) -> str:
    response = client.post("/v1/deals", json=deal_body(), headers=auth_headers("analyst"))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload(client, deal_id: str, pages: list[str], document_type: str = "rhp", **fields):
    data = {"document_type": document_type, "source_owner": "Issuer"}
    data.update(fields)
    return client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers("analyst"),
        files={"file": ("source.pdf", make_text_pdf(pages), "application/pdf")},
        data=data,
    )


def _checks(client, deal_id: str) -> dict[str, dict]:
    response = client.get(f"/v1/deals/{deal_id}/policy-checks", headers=auth_headers("reviewer"))
    assert response.status_code == 200, response.text
    return {item["rule_code"]: item for item in response.json()}


def _input(client, deal_id: str, name: str, value: str, scale: str = "crore"):
    response = client.post(
        f"/v1/deals/{deal_id}/inputs",
        headers=auth_headers("analyst"),
        json={"name": name, "value": value, "scale": scale, "reason": "recorded for the working"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_correction_versions_the_field_and_reruns_policy(client):
    deal_id = _deal(client)
    assert _upload(client, deal_id, rhp_pages()).status_code == 201
    assert _drain()[-1] == "idle"
    fields = client.get(f"/v1/deals/{deal_id}/fields", headers=auth_headers("reviewer")).json()
    original = next(row for row in fields if row["field_name"] == "pat" and row["period"] == "FY2024")
    assert original["value_numeric"] == "600000000.000000"

    denied = client.post(
        f"/v1/deals/{deal_id}/fields/{original['id']}/corrections",
        headers=auth_headers("analyst"),
        json={"reason": "analysts do not revise extracted figures", "value_numeric": "-1"},
    )
    assert denied.status_code == 403
    approver = client.post(
        f"/v1/deals/{deal_id}/fields/{original['id']}/corrections",
        headers=auth_headers("approver"),
        json={"reason": "approvers do not revise extracted figures", "value_numeric": "-1"},
    )
    assert approver.status_code == 403

    corrected = client.post(
        f"/v1/deals/{deal_id}/fields/{original['id']}/corrections",
        headers=auth_headers("reviewer"),
        json={"reason": "management confirmed a restated loss", "value_numeric": "-1000000"},
    )
    assert corrected.status_code == 201, corrected.text
    body = corrected.json()
    assert body["supersedes_field_id"] == original["id"]
    assert body["value_numeric"] == "-1000000.000000"
    assert body["is_current"] is True

    stored = client.get(
        f"/v1/deals/{deal_id}/fields/{original['id']}",
        headers=auth_headers("reviewer"),
    )
    assert stored.json()["value_numeric"] == "600000000.000000"
    assert stored.json()["is_current"] is False

    assert _drain()[-1] == "idle"
    assert _checks(client, deal_id)["PROFITABILITY_YEARS"]["status"] == "fail"
    runs = client.get(f"/v1/deals/{deal_id}/policy-runs", headers=auth_headers("reviewer")).json()
    assert len(runs) >= 2

    exported = client.get(f"/v1/deals/{deal_id}/audit-export", headers=auth_headers("approver"))
    assert exported.status_code == 200
    corrected_rows = [row for row in exported.json()["events"] if row["action"] == "field.corrected"]
    assert corrected_rows
    assert corrected_rows[-1]["original_value"] == "60.00 crore"
    assert corrected_rows[-1]["revised_value"] == "-1000000.000000"
    assert corrected_rows[-1]["actor"].startswith("reviewer:")
    assert "restated loss" in corrected_rows[-1]["rationale"]
    assert corrected_rows[-1]["version"] == "2"
    assert corrected_rows[-1]["before"]
    assert corrected_rows[-1]["after"]
    csv_export = client.get(f"/v1/deals/{deal_id}/audit-export.csv", headers=auth_headers("approver"))
    assert csv_export.status_code == 200
    assert csv_export.headers["content-type"].startswith("text/csv")
    assert "original_value,revised_value,actor,action,rationale" in csv_export.text


def test_approval_is_blocked_while_critical_exceptions_are_open(client):
    deal_id = _deal(client)
    assert _upload(client, deal_id, rhp_pages()).status_code == 201
    assert _drain()[-1] == "idle"
    report = client.get(f"/v1/deals/{deal_id}/exception-report", headers=auth_headers("reviewer"))
    assert report.status_code == 200, report.text
    assert report.json()["open_critical"] > 0
    kinds = {item["kind"] for item in report.json()["exceptions"]}
    assert "policy_breach" in kinds
    csv_report = client.get(
        f"/v1/deals/{deal_id}/exception-report.csv",
        headers=auth_headers("reviewer"),
    )
    assert "policy_breach" in csv_report.text

    missing = client.post(f"/v1/deals/{deal_id}/approvals", json={"decision": "approved"})
    assert missing.status_code == 401
    for role in ("analyst", "reviewer"):
        denied = client.post(
            f"/v1/deals/{deal_id}/approvals",
            headers=auth_headers(role),
            json={"decision": "approved", "comment": "not this role"},
        )
        assert denied.status_code == 403
    blocked = client.post(
        f"/v1/deals/{deal_id}/approvals",
        headers=auth_headers("approver"),
        json={"decision": "approved", "comment": "the working is complete"},
    )
    assert blocked.status_code == 409

    draft = client.post(
        f"/v1/deals/{deal_id}/approvals",
        headers=auth_headers("analyst"),
        json={"decision": "in_review"},
    )
    assert draft.status_code == 201
    assert draft.json()["decision"] == "in_review"
    assert draft.json()["approver_id"] is None


def test_role_permissions_on_policy_and_review(client):
    deal_id = _deal(client)
    queued = client.post(
        f"/v1/deals/{deal_id}/policy-evaluations",
        headers=auth_headers("reviewer"),
        json={"policy_code": "sample_institutional", "policy_version": "1"},
    )
    assert queued.status_code == 403
    accepted = client.post(
        f"/v1/deals/{deal_id}/policy-evaluations",
        headers=auth_headers("analyst"),
        json={},
    )
    assert accepted.status_code == 202, accepted.text
    replay = client.post(
        f"/v1/deals/{deal_id}/policy-evaluations",
        headers=auth_headers("analyst"),
        json={"policy_code": "sample_institutional", "policy_version": "1"},
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    other = client.post(
        f"/v1/deals/{deal_id}/policy-evaluations",
        headers=auth_headers("analyst"),
        json={"policy_version": "9"},
    )
    assert other.status_code == 409


def test_an_unknown_policy_version_blocks_the_conclusion(client):
    deal_id = _deal(client)
    queued = client.post(
        f"/v1/deals/{deal_id}/policy-evaluations",
        headers=auth_headers("analyst"),
        json={"policy_code": "sample_institutional", "policy_version": "9"},
    )
    assert queued.status_code == 202, queued.text
    assert _drain()[-1] == "idle"
    runs = client.get(f"/v1/deals/{deal_id}/policy-runs", headers=auth_headers("reviewer")).json()
    assert runs[0]["overall_status"] == "blocked"
    assert "unconfirmed" in runs[0]["overall_reason"]
    checks = client.get(f"/v1/deals/{deal_id}/policy-checks", headers=auth_headers("reviewer")).json()
    assert checks
    assert {item["status"] for item in checks} == {"blocked"}


def test_sample_issuer_passes_after_inputs_and_a_reviewer_closes_exceptions(client):
    deal_id = _deal(client)
    assert _upload(client, deal_id, rhp_pages()).status_code == 201
    assert _drain()[-1] == "idle"
    for name, value, scale in (
        ("proposed_allocation", "10", "crore"),
        ("existing_group_exposure", "0", "crore"),
        ("existing_industry_exposure", "0", "crore"),
        ("allotment_price", "320", "unit"),
        ("issuer_limit", "100", "crore"),
        ("issuer_used", "40", "crore"),
        ("annual_limit", "500", "crore"),
        ("annual_used", "50", "crore"),
        ("exposure_limit", "200", "crore"),
        ("exposure_used", "10", "crore"),
    ):
        _input(client, deal_id, name, value, scale)
    assert _drain()[-1] == "idle"
    by_rule = _checks(client, deal_id)
    for rule_id in (
        "RATING_FLOOR",
        "POST_ISSUE_MCAP_MIN",
        "PROFITABILITY_YEARS",
        "FREE_FLOAT_MIN_PCT",
        "HOLDING_LIMIT_PCT",
        "GROUP_CONCENTRATION_MAX",
        "STOP_LOSS_PCT",
        "ISSUER_LIMIT",
        "ANNUAL_LIMIT",
        "EXPOSURE_LIMIT",
    ):
        assert by_rule[rule_id]["status"] == "pass", rule_id
    assert by_rule["ISSUER_LIMIT"]["details"]["headroom_crore"] == "50.000000"
    assert by_rule["ANNUAL_LIMIT"]["details"]["headroom_crore"] == "440.000000"
    assert by_rule["EXPOSURE_LIMIT"]["details"]["headroom_crore"] == "180.000000"
    assert by_rule["STOP_LOSS_PCT"]["details"]["trigger_from_allotment_price"] == "304.000000"

    still_blocked = client.post(
        f"/v1/deals/{deal_id}/approvals",
        headers=auth_headers("approver"),
        json={"decision": "approved", "comment": "current checks pass"},
    )
    assert still_blocked.status_code == 409

    report = client.get(f"/v1/deals/{deal_id}/exception-report", headers=auth_headers("reviewer")).json()
    for item in report["exceptions"]:
        if item["status"] != "open" or item["severity"] != "critical":
            continue
        note = client.post(
            f"/v1/deals/{deal_id}/exceptions/{item['id']}/comments",
            headers=auth_headers("approver"),
            json={"body": "seen by the approver"},
        )
        assert note.status_code == 201, note.text
        closed = client.post(
            f"/v1/deals/{deal_id}/exceptions/{item['id']}/resolve",
            headers=auth_headers("reviewer"),
            json={"rationale": "the later evaluation supplies the missing input"},
        )
        assert closed.status_code == 200, closed.text

    approved = client.post(
        f"/v1/deals/{deal_id}/approvals",
        headers=auth_headers("approver"),
        json={"decision": "approved", "comment": "critical exceptions are closed"},
    )
    assert approved.status_code == 201, approved.text
    assert approved.json()["decision"] == "approved"
    assert approved.json()["approver_id"]


def test_a_conflict_keeps_both_values_until_a_reviewer_picks_one(client):
    deal_id = _deal(client)
    assert _upload(client, deal_id, rhp_pages()).status_code == 201
    assert _drain()[-1] == "idle"
    conflict = _upload(client, deal_id, [conflicting_price_page()], document_type="issuer_filing")
    assert conflict.status_code == 201, conflict.text
    assert _drain()[-1] == "idle"
    report = client.get(f"/v1/deals/{deal_id}/exceptions", headers=auth_headers("reviewer")).json()
    opened = next(item for item in report if item["kind"] == "conflict")
    suggestion = opened["details"]["suggestion"]
    assert suggestion["applied"] is False
    assert suggestion["document_type"] == "rhp"
    fields = client.get(f"/v1/deals/{deal_id}/fields", headers=auth_headers("reviewer")).json()
    chosen = next(row for row in fields if row["id"] == suggestion["field_id"])
    assert chosen["value_numeric"] == "320.000000"
    resolved = client.post(
        f"/v1/deals/{deal_id}/exceptions/{opened['id']}/resolve",
        headers=auth_headers("reviewer"),
        json={"rationale": "the offer document is the preferred source", "field_id": chosen["id"]},
    )
    assert resolved.status_code == 200, resolved.text
    untouched = client.get(
        f"/v1/deals/{deal_id}/fields/{chosen['id']}",
        headers=auth_headers("reviewer"),
    )
    assert untouched.json()["value_numeric"] == "320.000000"
    assert untouched.json()["is_current"] is False
    assert _drain()[-1] == "idle"
    current = client.get(
        f"/v1/deals/{deal_id}/fields?current_only=true",
        headers=auth_headers("reviewer"),
    ).json()
    live = [row for row in current if row["field_name"] == "price_band_lower"]
    assert len(live) == 1
    assert live[0]["validation_status"] == "valid"
    assert live[0]["value_numeric"] == "320.000000"
    assert live[0]["supersedes_field_id"] == chosen["id"]


def test_a_stale_exchange_snapshot_opens_a_critical_exception(client):
    deal_id = _deal(client)
    assert _upload(client, deal_id, rhp_pages()).status_code == 201
    old = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    uploaded = _upload(
        client,
        deal_id,
        ["Last traded price: INR 330 per share"],
        document_type="exchange_snapshot",
        source_retrieved_at=old,
    )
    assert uploaded.status_code == 201, uploaded.text
    assert _drain()[-1] == "idle"
    report = client.get(f"/v1/deals/{deal_id}/exception-report", headers=auth_headers("reviewer")).json()
    stale = [item for item in report["exceptions"] if item["kind"] == "stale_market"]
    assert len(stale) == 1
    assert stale[0]["severity"] == "critical"
    assert stale[0]["status"] == "open"
