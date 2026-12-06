"""A narrative number has to be a stored fact or metric."""

from decimal import Decimal

from ipolens.narrative import (
    CitedCard,
    accept_narrative,
    allowed_numbers,
    deterministic_narrative,
    validate_narrative,
)

_REJECTED = "Narrative was rejected because a number did not match a stored fact or metric."


def _card() -> CitedCard:
    return CitedCard(
        id="fact-1",
        kind="fact",
        label="issue size",
        numeric=Decimal("12000000000.000000"),
        text=None,
        period=None,
        source="prospectus.pdf",
        page="1",
    )


def test_a_made_up_number_is_rejected_even_when_the_citation_is_real():
    card = _card()
    text = "The recorded issue size is 99999 [fact:fact-1]."
    reason = validate_narrative(text, allowed_numbers([card]))
    assert reason == "a number does not match a stored fact or metric"
    kept, origin = accept_narrative(text, [card], rejected_label=_REJECTED)
    assert "99999" not in kept
    assert origin == "rejected"


def test_a_number_without_a_citation_is_rejected():
    reason = validate_narrative("Issue size is 12000000000.", allowed_numbers([_card()]))
    assert reason == "a sentence with a number does not cite a fact or metric"


def test_the_fake_provider_cites_the_stored_decimal():
    card = _card()
    text = deterministic_narrative("Issue Details", [card])
    assert validate_narrative(text, allowed_numbers([card])) is None
    assert "[fact:fact-1]" in text
    assert "12000000000.000000" in text


def test_a_text_token_does_not_authorise_a_different_number():
    card = CitedCard(id="fact-2", kind="fact", label="date", text="FY2024", numeric=None)
    allowed = allowed_numbers([card])
    assert allowed.matches("2024")
    assert not allowed.matches("3")
    text = "The year is 3 [fact:fact-2]."
    assert validate_narrative(text, allowed) == "a number does not match a stored fact or metric"
