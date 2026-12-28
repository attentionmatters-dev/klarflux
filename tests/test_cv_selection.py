"""Tests for selection and form of CV lines, with the synthetic candidate."""

from __future__ import annotations

import pytest

from klarflux.cv_selection import CvLine, PassedOver, check_selection

GOOD_LINE = CvLine(
    text="Discovery: With rework eating up releases at Muster AG, built customer interviews "
    "into quarterly planning; rework fell by a third.",
    ids=("MU-02",),
    requirement="Product discovery",
    relevance="direct",
    context="With rework eating up releases",
    output="built customer interviews into quarterly planning",
    outcome="rework fell by a third",
)
PASSED_OVER = (
    PassedOver(id="MU-01", reason="renewal, not asked for"),
    PassedOver(id="FI-01", reason="weaker proof"),
)


def selection_checks(
    *lines: CvLine, passed_over: tuple[PassedOver, ...] = PASSED_OVER, cv_text: str | None = None
) -> dict[str, tuple[bool, str]]:
    text = "\n".join(line.text for line in lines) if cv_text is None else cv_text
    checks = check_selection(
        lines,
        passed_over=passed_over,
        inventory_ids=("MU-01", "MU-02", "FI-01"),
        weights={"Product discovery": "must", "Pricing": "nice"},
        cv_text=text,
    )
    return {c.name: (c.passed, c.detail) for c in checks}


def test_line_with_context_output_and_outcome_passes() -> None:
    assert all(passed for passed, _ in selection_checks(GOOD_LINE).values())


def test_bundle_without_cv_lines_fails() -> None:
    assert selection_checks()["cv-line-form"][0] is False


@pytest.mark.parametrize(
    ("change", "fault"),
    [
        ({"outcome": ""}, "no outcome"),
        ({"context": " "}, "no context"),
        ({"outcome": "revenue doubled"}, "outcome not in the line"),
        ({"text": GOOD_LINE.text + " and more" * 10}, "words"),
    ],
)
def test_line_off_the_form_is_named(change: dict[str, str], fault: str) -> None:
    passed, detail = selection_checks(GOOD_LINE.model_copy(update=change))["cv-line-form"]
    assert not passed
    assert fault in detail


def test_line_missing_in_the_cv_fails() -> None:
    assert selection_checks(GOOD_LINE, cv_text="Another line")["cv-line-form"][0] is False


def test_line_without_outcome_passes_only_by_the_candidates_decision() -> None:
    kept = GOOD_LINE.model_copy(update={"outcome": "", "kept_without_outcome": "still running"})
    assert selection_checks(kept)["cv-line-form"] == (True, "1 lines, 1 kept without outcome")


def test_too_few_lines_for_must_or_core_requirements_fail() -> None:
    nice = GOOD_LINE.model_copy(update={"requirement": "Pricing"})
    frame = GOOD_LINE.model_copy(update={"requirement": "none", "relevance": "frame"})
    assert selection_checks(GOOD_LINE, GOOD_LINE, frame)["cv-line-relevance"][0] is True
    assert selection_checks(GOOD_LINE, nice)["cv-line-relevance"][0] is False


def test_line_for_an_unknown_requirement_fails() -> None:
    line = GOOD_LINE.model_copy(update={"requirement": "Sounds good"})
    assert "Sounds good" in selection_checks(line)["cv-line-relevance"][1]


def test_inventory_entry_without_a_decision_is_named() -> None:
    passed, detail = selection_checks(GOOD_LINE, passed_over=PASSED_OVER[:1])["selection-complete"]
    assert not passed
    assert "FI-01" in detail
