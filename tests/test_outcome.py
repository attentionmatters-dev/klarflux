"""Public outcome figures (docs/product/outcome-kpis.md)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from klarflux.models import (
    Decision,
    EvaluationRow,
    Posting,
    PostingVerdict,
    RoleFit,
    RoleFitResult,
    Verdict,
)
from klarflux.outcome import (
    MIN_DECIDED,
    NAMES,
    PREFIX,
    Figures,
    compute,
    latest_sample,
    publish,
    render,
)
from klarflux.storage import InMemoryStorage
from klarflux.title_triage import DISMISS_REASON, Texts
from tests.factories import posting

DAY = date(2026, 12, 14)
RUN_AT = datetime(2026, 12, 21, 6, 0, tzinfo=UTC)
TEXT_SOURCE = "example-board"
TEXTS = Texts(sources=frozenset({TEXT_SOURCE}))


def post(number: int, source: str = TEXT_SOURCE, found_on: date = DAY) -> Posting:
    url = f"https://jobs.example.com/{number}"
    return posting(posting_key=url, url=url, source_id=source, found_on=found_on)


def fit(number: int, value: str = "fits") -> RoleFitResult:
    return RoleFitResult(
        posting_key=f"https://jobs.example.com/{number}",
        classified_on=DAY,
        fit=RoleFit(value),
        reason="Synthetic reason.",
        model="synthetic-model",
        profile_version="v1",
    )


def verdict(number: int, value: str, reason: str | None = None) -> PostingVerdict:
    return PostingVerdict(
        posting_key=f"https://jobs.example.com/{number}",
        given_on=DAY,
        verdict=Verdict(value),
        reason=reason,
        taken_over_on=DAY,
    )


def sample(monday: date, checked: int, wrong: int) -> list[EvaluationRow]:
    return [
        EvaluationRow(
            evaluated_on=monday,
            period_start=monday,
            period_end=monday,
            final=True,
            touchpoint="sorted-out-sample",
            arm="champion",
            subject="all",
            metric=metric,
            value=Decimal(value),
            n=checked,
        )
        for metric, value in (("sample_checked_count", checked), ("sample_wrong_count", wrong))
    ]


def test_payload_holds_only_known_series_with_numbers() -> None:
    payload = render(
        Figures(
            run_at=RUN_AT,
            precision=Decimal("0.75"),
            sample_wrong=Decimal("0.05"),
            sample_week=DAY,
        )
    )
    line = re.compile(rf"^{PREFIX}([a-z_]+) (-?\d+(\.\d+)?)$")
    names = []
    for text in payload.splitlines():
        if text.startswith("# TYPE "):
            continue
        found = line.match(text)
        assert found, text
        names.append(found[1])
    assert sorted(names) == sorted(NAMES)
    assert f"{PREFIX}run_timestamp_seconds {int(RUN_AT.timestamp())}" in payload


def test_payload_carries_no_content_from_the_sheet(tmp_path: Path) -> None:
    storage = InMemoryStorage()
    storage.postings = [post(1)]
    storage.role_fits = [fit(1)]
    target = tmp_path / "figures.prom"
    publish(storage, str(target), RUN_AT)
    payload = target.read_text(encoding="utf-8")
    for text in ("example.com", "Product Manager", "Example Analytics", "Synthetic"):
        assert text not in payload
    assert "{" not in payload


def test_publish_without_path_writes_nothing(tmp_path: Path) -> None:
    publish(InMemoryStorage(), "", RUN_AT)
    assert list(tmp_path.iterdir()) == []


NOVEMBER = date(2026, 11, 20)


def decided(number: int, decision: Decision | None, given_on: date = NOVEMBER) -> PostingVerdict:
    """A verdict with the decision, or a dismissal without one."""
    return PostingVerdict(
        posting_key=f"https://jobs.example.com/{number}",
        given_on=given_on,
        verdict=Verdict.KEEP if decision else Verdict.DISMISS,
        decision=decision,
        taken_over_on=given_on,
    )


def precision_of(verdicts: list[PostingVerdict], source: str = TEXT_SOURCE) -> Decimal | None:
    """Precision in a run of December 2026, with one posting per verdict."""
    numbers = range(1, len(verdicts) + 1)
    postings = [post(n, source=source) for n in numbers]
    return compute(postings, [fit(n) for n in numbers], verdicts, [], TEXTS, RUN_AT).precision


def test_precision_is_the_share_to_apply_to_in_whole_percent() -> None:
    verdicts = [decided(1, Decision.APPLY), decided(2, Decision.APPLY_WITH_QUESTION)]
    verdicts += [decided(n, None) for n in range(3, 22)]
    assert precision_of(verdicts) == Decimal("0.10")  # 2 of 21


def test_precision_leaves_out_postings_not_decided_yet() -> None:
    verdicts = [decided(1, Decision.READ_FIRST), decided(2, Decision.ASK_FIRST)]
    verdicts += [decided(n, Decision.APPLY) for n in range(3, 3 + MIN_DECIDED)]
    assert precision_of(verdicts) == Decimal(1)


def test_precision_is_missing_below_the_minimum() -> None:
    enough = [decided(n, Decision.APPLY) for n in range(1, MIN_DECIDED + 1)]
    assert precision_of(enough) == Decimal(1)
    assert precision_of(enough[:-1]) is None


def test_precision_counts_only_the_last_completed_month() -> None:
    for day in (date(2026, 10, 31), date(2026, 12, 1)):
        verdicts = [decided(n, Decision.APPLY, day) for n in range(1, MIN_DECIDED + 1)]
        assert precision_of(verdicts) is None


def test_precision_ignores_the_title_triage_and_postings_without_text() -> None:
    verdicts = [decided(n, Decision.APPLY) for n in range(1, MIN_DECIDED + 1)]
    assert precision_of(verdicts, source="example-alert") is None
    triage = [
        v.model_copy(
            update={"reason": DISMISS_REASON, "decision": None, "verdict": Verdict.DISMISS}
        )
        for v in verdicts
    ]
    assert precision_of(triage) is None


def test_the_latest_checked_sample_counts() -> None:
    rows = sample(date(2026, 12, 7), 20, 4) + sample(date(2026, 12, 14), 20, 1)
    assert latest_sample(rows) == (Decimal("0.05"), date(2026, 12, 14))
    assert latest_sample([]) == (None, None)
