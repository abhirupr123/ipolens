"""Shared request helpers. No database import, so this module is safe to load early."""

KEYS = {
    "admin": "test-admin-key",
    "analyst": "test-analyst-key",
    "reviewer": "test-reviewer-key",
    "approver": "test-approver-key",
}


def auth_headers(role: str = "analyst") -> dict[str, str]:
    return {"X-API-Key": KEYS[role]}


def deal_body(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "name": "Tonbo Imaging India Limited",
        "issuer_name": "Tonbo Imaging India Limited",
        "issue_type": "mainboard",
        "confidentiality": "internal",
        "reference_code": "TONBO-IPO",
    }
    body.update(overrides)
    return body
