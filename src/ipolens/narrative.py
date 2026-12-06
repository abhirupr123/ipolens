"""Narrative for an IC note, checked against stored numbers.

The model may only be shown verified facts and calculated results. A sentence
that contains a number must cite one of those ids. A number that is not one of
those values is rejected. The recommendation section is not sent to the model.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from ipolens.money import quantize

_CITATION = re.compile(r"\[(fact|metric):([^\]]+)\]")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _sentences(text: str) -> list[str]:
    """Split on sentence punctuation that is followed by whitespace.

    A decimal point is followed by a digit, so 12000000000.000000 stays in one
    sentence with its citation.
    """
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]


@dataclass(frozen=True, slots=True)
class CitedCard:
    id: str
    kind: str
    label: str
    numeric: Decimal | None = None
    text: str | None = None
    period: str | None = None
    source: str = ""
    page: str = ""


@dataclass(frozen=True, slots=True)
class AllowedNumbers:
    ids: frozenset[str]
    numerics: tuple[Decimal, ...]
    tokens: frozenset[str]

    def matches(self, token: str) -> bool:
        plain = token.replace(",", "")
        if plain in self.tokens:
            return True
        try:
            number = Decimal(plain)
        except Exception:
            return False
        for stored in self.numerics:
            if number == stored or quantize(number) == quantize(stored):
                return True
        return False


@dataclass(frozen=True, slots=True)
class SectionDraft:
    name: str
    verified_facts: list[dict]
    calculated_facts: list[dict]
    narrative: str
    sources: list[dict]
    reviewer_status: str
    narrative_origin: str


def allowed_numbers(cards: list[CitedCard]) -> AllowedNumbers:
    ids: set[str] = set()
    numerics: list[Decimal] = []
    tokens: set[str] = set()
    for card in cards:
        if card.id:
            ids.add(card.id)
        if card.numeric is not None:
            numerics.append(card.numeric)
        for text in (card.text, card.period, card.label):
            if not text:
                continue
            for token in _NUMBER.findall(text):
                tokens.add(token.replace(",", ""))
    return AllowedNumbers(ids=frozenset(ids), numerics=tuple(numerics), tokens=frozenset(tokens))


def validate_narrative(text: str, allowed: AllowedNumbers) -> str | None:
    """Return a rejection reason, or None when every number is cited and stored."""
    if not text.strip():
        return None
    for sentence in _sentences(text):
        citations = _CITATION.findall(sentence)
        stripped = _CITATION.sub(" ", sentence)
        numbers = _NUMBER.findall(stripped)
        if not numbers:
            continue
        if not citations:
            return "a sentence with a number does not cite a fact or metric"
        for _kind, cited_id in citations:
            if cited_id not in allowed.ids:
                return "a citation does not name a stored fact or metric"
        for token in numbers:
            if not allowed.matches(token):
                return "a number does not match a stored fact or metric"
    return None


def deterministic_narrative(section: str, cards: list[CitedCard]) -> str:
    """Stable prose for tests. Every number is the stored decimal and is cited."""
    sentences = [f"{section} is drafted from cited figures in the working."]
    for card in cards[:8]:
        kind = "metric" if card.kind == "metric" else "fact"
        if card.numeric is None:
            sentences.append(f"The recorded {card.label} is stated in the source [{kind}:{card.id}].")
            continue
        shown = format(card.numeric, "f")
        sentences.append(f"The recorded {card.label} is {shown} [{kind}:{card.id}].")
    return " ".join(sentences)


def narrative_prompt(section: str, cards: list[CitedCard]) -> str:
    lines = [
        f"Write the {section} section of an IPO working note.",
        "Use only the facts and metrics below. Do not recommend an investment.",
        "Every sentence that contains a number must cite it as [fact:ID] or [metric:ID].",
        "Do not introduce a number that is not in the list.",
        "",
    ]
    for card in cards:
        value = format(card.numeric, "f") if card.numeric is not None else (card.text or "")
        lines.append(f"- {card.kind} {card.id} {card.label} {card.period or ''} {value}")
    return "\n".join(lines)


def accept_narrative(text: str, cards: list[CitedCard], *, rejected_label: str) -> tuple[str, str]:
    """Return (narrative, origin). A rejected draft is replaced by a sentence with no number."""
    reason = validate_narrative(text, allowed_numbers(cards))
    if reason is None:
        return text, "ai"
    return rejected_label, "rejected"


def build_sections(snapshot: object, template: object, narrator: object | None) -> list[SectionDraft]:
    """Assemble IC-note sections from the template and the working snapshot."""
    drafts: list[SectionDraft] = []
    labels = template  # OutputTemplateDef
    rejected = labels.label(
        "narrative_rejected",
        "Narrative was rejected because a number did not match a stored fact or metric.",
    )
    no_figures = labels.label("no_figures", "No cited figures are stored for this section.")
    system_recommendation = labels.label(
        "system_recommendation",
        "A person writes the recommendation. The system does not recommend.",
    )
    for spec in labels.sections():
        name = str(spec.get("name") or "")
        if spec.get("recommendation"):
            drafts.append(
                SectionDraft(
                    name=name,
                    verified_facts=[],
                    calculated_facts=[],
                    narrative=system_recommendation,
                    sources=[],
                    reviewer_status="unreviewed",
                    narrative_origin="system",
                )
            )
            continue
        cards = _cards_for(snapshot, spec)
        verified = [_public(card) for card in cards if card.kind == "fact"]
        calculated = [_public(card) for card in cards if card.kind == "metric"]
        sources = _sources(cards)
        if narrator is None or not cards:
            narrative = "" if cards else no_figures
            origin = "none"
        else:
            written = narrator.narrate(name, cards)
            narrative, origin = accept_narrative(written, cards, rejected_label=rejected)
        if not narrative and not cards:
            narrative = no_figures
        drafts.append(
            SectionDraft(
                name=name,
                verified_facts=verified,
                calculated_facts=calculated,
                narrative=narrative,
                sources=sources,
                reviewer_status="unreviewed",
                narrative_origin=origin,
            )
        )
    return drafts


def _cards_for(snapshot: object, spec: dict) -> list[CitedCard]:
    field_names = set(spec.get("fields") or [])
    metric_names = set(spec.get("metrics") or [])
    cards: list[CitedCard] = []
    for fact in snapshot.facts:  # type: ignore[attr-defined]
        if fact.name not in field_names:
            continue
        if fact.validation_status != "valid":
            continue
        cards.append(
            CitedCard(
                id=fact.id,
                kind="fact",
                label=_label(fact.name, fact.period, fact.entity),
                numeric=fact.numeric,
                text=fact.text,
                period=fact.period,
                source=fact.source_file,
                page=fact.page,
            )
        )
    for metric in snapshot.metrics:  # type: ignore[attr-defined]
        if metric.formula_id not in metric_names or metric.status != "none" or metric.numeric is None:
            continue
        cards.append(
            CitedCard(
                id=metric.id,
                kind="metric",
                label=_label(metric.formula_id, metric.period, None),
                numeric=metric.numeric,
                text=None,
                period=metric.period,
                source="calculation",
                page="not applicable",
            )
        )
    if spec.get("policy"):
        for check in snapshot.checks:  # type: ignore[attr-defined]
            cards.append(
                CitedCard(
                    id=check.id,
                    kind="metric",
                    label=check.rule_code,
                    numeric=check.actual_numeric,
                    text=check.actual_text,
                    period=None,
                    source="policy",
                    page=check.clause or "not applicable",
                )
            )
    return cards


def _public(card: CitedCard) -> dict:
    return {
        "id": card.id,
        "label": card.label,
        "value": format(card.numeric, "f") if card.numeric is not None else card.text,
        "period": card.period,
        "source": card.source,
        "page": card.page,
    }


def _sources(cards: list[CitedCard]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    rows: list[dict] = []
    for card in cards:
        key = (card.source, card.page)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"source": card.source, "page": card.page, "id": card.id})
    return rows


def _label(name: str, period: str | None, entity: str | None) -> str:
    label = name.replace("_", " ")
    if period:
        label = f"{label} {period}"
    if entity:
        label = f"{label} {entity}"
    return label
