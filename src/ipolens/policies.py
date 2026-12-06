"""Policy packs are data. This module loads them. Evaluation lives in policy_engine.

The bundled file is the sample institutional policy. A row in `policy_packs`
stores the same document as JSON when a team keeps a copy in the database.
Thresholds, clause text, and applicability live in the document, not in the rule id.
"""

import json
from dataclasses import dataclass
from pathlib import Path

_PACK_PATH = Path(__file__).resolve().parent / "policies" / "sample_institutional.json"


@dataclass(frozen=True, slots=True)
class PolicyRuleDef:
    id: str
    title: str
    description: str
    metric: str
    comparator: str
    threshold: str
    unit: str
    outlook: str | None = None
    clause: str = ""
    clause_text: str = ""
    applicability: str = "always"
    watch_utilisation_pct: str | None = None
    limit_input: str | None = None
    used_input: str | None = None
    proposed_input: str | None = None


@dataclass(frozen=True, slots=True)
class PolicyPackDef:
    code: str
    name: str
    version: str
    description: str
    rules: tuple[PolicyRuleDef, ...]
    confirmed: bool = False

    def as_document(self) -> dict[str, object]:
        if self.code == "sample_institutional" and _PACK_PATH.is_file():
            return json.loads(_PACK_PATH.read_text())
        return {
            "code": self.code,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "confirmed": self.confirmed,
            "rules": [_rule_document(rule) for rule in self.rules],
        }


def load_sample_policy() -> PolicyPackDef:
    payload = json.loads(_PACK_PATH.read_text())
    return pack_from_document(payload)


def pack_from_document(payload: dict[str, object]) -> PolicyPackDef:
    rules_raw = payload.get("rules")
    if not isinstance(rules_raw, list) or not rules_raw:
        raise ValueError("policy pack has no rules")
    rules: list[PolicyRuleDef] = []
    seen: set[str] = set()
    for item in rules_raw:
        if not isinstance(item, dict):
            raise ValueError("policy rule must be an object")
        rule_id = str(item.get("id") or "")
        threshold = str(item.get("threshold") or "")
        if not rule_id or not threshold:
            raise ValueError("policy rule needs an id and a threshold")
        if rule_id in seen:
            raise ValueError(f"duplicate policy rule id: {rule_id}")
        seen.add(rule_id)
        outlook = item.get("outlook")
        comparator = str(item.get("comparator") or item.get("operator") or "")
        rules.append(
            PolicyRuleDef(
                id=rule_id,
                title=str(item.get("title") or ""),
                description=str(item.get("description") or ""),
                metric=str(item.get("metric") or ""),
                comparator=comparator,
                threshold=threshold,
                unit=str(item.get("unit") or ""),
                outlook=str(outlook) if isinstance(outlook, str) else None,
                clause=str(item.get("clause") or ""),
                clause_text=str(item.get("clause_text") or item.get("description") or ""),
                applicability=str(item.get("applicability") or "always"),
                watch_utilisation_pct=_optional_str(item.get("watch_utilisation_pct")),
                limit_input=_optional_str(item.get("limit_input")),
                used_input=_optional_str(item.get("used_input")),
                proposed_input=_optional_str(item.get("proposed_input")),
            )
        )
    return PolicyPackDef(
        code=str(payload.get("code") or ""),
        name=str(payload.get("name") or ""),
        version=str(payload.get("version") or ""),
        description=str(payload.get("description") or ""),
        rules=tuple(rules),
        confirmed=payload.get("confirmed") is True,
    )


def _rule_document(rule: PolicyRuleDef) -> dict[str, object]:
    return {
        "id": rule.id,
        "title": rule.title,
        "description": rule.description,
        "metric": rule.metric,
        "comparator": rule.comparator,
        "threshold": rule.threshold,
        "unit": rule.unit,
        "outlook": rule.outlook,
        "clause": rule.clause,
        "clause_text": rule.clause_text,
        "applicability": rule.applicability,
        "watch_utilisation_pct": rule.watch_utilisation_pct,
        "limit_input": rule.limit_input,
        "used_input": rule.used_input,
        "proposed_input": rule.proposed_input,
    }


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
