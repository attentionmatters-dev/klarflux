"""Outcome figures of the run (docs/product/outcome-kpis.md).

Computed after a successful run from what the sheet holds, and written in the
Prometheus text format to the file named by ``KLARFLUX_OUTCOME_FILE``. A
separate job without Google access pushes the file to the platform's
Pushgateway (fruehlux ADR-0034). The logs of that job are public, so every
figure must be fit for publication: shares only, no label, and nothing from
which a number of decisions or applications could be derived (ADR-0011, P8).
No model call (P4).

- **Precision:** of the postings Klarflux judged from their text and the
  candidate decided on in the last completed calendar month, the share the
  candidate decided to apply to, in whole percent. Left out below
  ``MIN_DECIDED`` decisions. Decisions in the title triage do not count.
- **Sample:** share of wrong exclusions in the latest checked weekly sample of
  ``sorted_out``, for the platform's alert.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from klarflux.logging import log_event
from klarflux.models import (
    APPLY_DECISIONS,
    EvaluationRow,
    Posting,
    PostingVerdict,
    RoleFitResult,
    Verdict,
    latest_verdicts,
)
from klarflux.sorted_out_sample import TOUCHPOINT as SAMPLE_TOUCHPOINT
from klarflux.storage import Storage
from klarflux.title_triage import Texts, is_triage_dismissal

PREFIX = "outcome_klarflux_"
MIN_DECIDED = 20
"""Fewer decisions in a month say little and could be counted back from the percentage."""
NAMES = (
    "precision_ratio",
    "sample_wrong_ratio",
    "sample_week_timestamp_seconds",
    "run_timestamp_seconds",
)
"""Every series the file may hold, without the prefix; none carries a label."""


@dataclass(frozen=True)
class Figures:
    run_at: datetime
    precision: Decimal | None = None
    sample_wrong: Decimal | None = None
    sample_week: date | None = None


def judged_from_text(
    postings: Iterable[Posting], role_fits: Iterable[RoleFitResult], texts: Texts
) -> set[str]:
    """Postings with at least one valid role fit judged from a text."""
    by_key = {p.posting_key: p for p in postings}
    return {
        fit.posting_key
        for fit in role_fits
        if fit.valid
        and fit.posting_key in by_key
        and not texts.from_title(by_key[fit.posting_key], fit)
    }


def last_month(today: date) -> tuple[date, date]:
    """First and last day of the last completed calendar month."""
    end = today.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def precision(
    verdicts: Sequence[PostingVerdict], judged: set[str], period: tuple[date, date]
) -> Decimal | None:
    """Share of decided shortlist postings the candidate decided to apply to, in whole percent.

    The latest verdict of a posting counts. Kept postings the candidate wants to
    read or ask about first are not decided yet.
    """
    start, end = period
    decided = [
        verdict
        for key, verdict in latest_verdicts(verdicts).items()
        if key in judged
        and start <= verdict.given_on <= end
        and not is_triage_dismissal(verdict.reason)
        and (verdict.verdict is Verdict.DISMISS or verdict.decision in APPLY_DECISIONS)
    ]
    if len(decided) < MIN_DECIDED:
        return None
    applying = sum(verdict.decision in APPLY_DECISIONS for verdict in decided)
    return round(Decimal(applying) / len(decided), 2)


def latest_sample(rows: Iterable[EvaluationRow]) -> tuple[Decimal | None, date | None]:
    """Share of wrong exclusions in the latest checked weekly sample, and its week."""
    checked: dict[date, Decimal] = {}
    wrong: dict[date, Decimal] = {}
    for row in rows:
        if row.touchpoint != SAMPLE_TOUCHPOINT or not row.final:
            continue
        if row.metric == "sample_checked_count":
            checked[row.period_start] = row.value
        elif row.metric == "sample_wrong_count":
            wrong[row.period_start] = row.value
    weeks = sorted(set(checked) & set(wrong))
    if not weeks:
        return None, None
    week = weeks[-1]
    return (wrong[week] / checked[week] if checked[week] else None), week


def compute(
    postings: Sequence[Posting],
    role_fits: Sequence[RoleFitResult],
    verdicts: Sequence[PostingVerdict],
    evaluations: Sequence[EvaluationRow],
    texts: Texts,
    run_at: datetime,
) -> Figures:
    judged = judged_from_text(postings, role_fits, texts)
    sample_wrong, sample_week = latest_sample(evaluations)
    return Figures(
        run_at=run_at,
        precision=precision(verdicts, judged, last_month(run_at.date())),
        sample_wrong=sample_wrong,
        sample_week=sample_week,
    )


def _values(figures: Figures) -> Mapping[str, Decimal | float | None]:
    week = figures.sample_week
    return {
        "precision_ratio": figures.precision,
        "sample_wrong_ratio": figures.sample_wrong,
        "sample_week_timestamp_seconds": (
            datetime(week.year, week.month, week.day, tzinfo=UTC).timestamp() if week else None
        ),
        "run_timestamp_seconds": figures.run_at.timestamp(),
    }


def render(figures: Figures) -> str:
    """The figures in the Prometheus text format; missing figures are left out."""
    lines: list[str] = []
    for name, value in _values(figures).items():
        if value is None:
            continue
        number = str(int(value)) if name.endswith("_seconds") else f"{float(value):.4f}"
        lines += [f"# TYPE {PREFIX}{name} gauge", f"{PREFIX}{name} {number}"]
    return "\n".join(lines) + "\n"


def write(path: Path, figures: Figures) -> None:
    path.write_text(render(figures), encoding="utf-8")


def publish(storage: Storage, path: str, run_at: datetime) -> None:
    """Write the figures where ``path`` is set; never fails the run, logs counts only."""
    if not path:
        return
    try:
        figures = compute(
            storage.all_postings(),
            storage.all_role_fits(),
            storage.verdicts(),
            storage.evaluations(),
            Texts.read(storage),
            run_at,
        )
        write(Path(path), figures)
    except Exception:
        log_event("outcome.failed")
        return
    log_event("outcome.written", series=render(figures).count("# TYPE"))
