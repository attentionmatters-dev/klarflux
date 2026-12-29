"""Outcome figures of the run (docs/product/outcome-kpis.md).

Computed after a successful run from what the sheet holds, and written in the
Prometheus text format to the file named by ``KLARFLUX_OUTCOME_FILE``. A
separate job without Google access pushes the file to the platform's
Pushgateway (fruehlux ADR-0034). The logs of that job are public, so every
figure must be fit for publication: whole days and whole percent, no label, and nothing from
which a number of decisions or applications could be derived (ADR-0011, P8).
No model call (P4).

- **Precision:** of the postings Klarflux judged from their text and the
  candidate decided on in the last completed calendar month, the share the
  candidate decided to apply to, in whole percent. Left out below
  ``MIN_DECIDED`` decisions. Decisions in the title triage do not count.
- **Days to application** (internal): average days from a posting's first finding
  to its first event ``applied``, last ``WINDOW_DAYS`` days, split into its parts
  (``klarflux.outcome_times``, klarflux#344).
- **Recall, estimate** (internal): kept postings against kept postings plus the
  postings sorted out wrongly, estimated from all checked weekly samples.
- **Without text** (internal): share of the postings found since the title triage
  started that have no role fit judged from a text.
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
    ApplicationEvent,
    EvaluationRow,
    Posting,
    PostingVerdict,
    RoleFitResult,
    Verdict,
    latest_verdicts,
)
from klarflux.outcome_times import days_to_application, shown_days, split_days
from klarflux.outcome_times import ratio as _ratio
from klarflux.sorted_out_sample import TOUCHPOINT as SAMPLE_TOUCHPOINT
from klarflux.storage import Storage
from klarflux.title_triage import Texts, in_window, is_triage_dismissal

PREFIX = "outcome_klarflux_"
MIN_DECIDED = 20
"""Fewer decisions in a month say little and could be counted back from the percentage."""
WINDOW_DAYS = 30
"""Days to application show the current state (owner, 2026-12-21)."""
NAMES = (
    "days_to_application",
    "days_to_decision",
    "days_decision_to_application",
    "days_to_shown",
    "days_shown_to_decision",
    "precision_ratio",
    "recall_ratio",
    "without_text_ratio",
    "sample_wrong_ratio",
    "sample_week_timestamp_seconds",
    "run_timestamp_seconds",
)
"""Every series the file may hold, without the prefix; none carries a label."""


@dataclass(frozen=True)
class Figures:
    run_at: datetime
    days_to_application: Decimal | None = None
    days_to_decision: Decimal | None = None
    days_decision_to_application: Decimal | None = None
    days_to_shown: Decimal | None = None
    days_shown_to_decision: Decimal | None = None
    precision: Decimal | None = None
    recall: Decimal | None = None
    without_text: Decimal | None = None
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


def kept_count(verdicts: Sequence[PostingVerdict], judged: set[str]) -> int:
    """Postings judged from text whose latest verdict is *keep*, since the start."""
    return sum(
        key in judged and verdict.verdict is Verdict.KEEP
        for key, verdict in latest_verdicts(verdicts).items()
    )


def sample_figures(
    rows: Iterable[EvaluationRow],
) -> tuple[Decimal | None, Decimal | None, date | None]:
    """Wrong share of all checked samples, of the latest sample, and its week."""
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
        return None, None, None
    overall = _ratio(sum(wrong[w] for w in weeks), sum(checked[w] for w in weeks))
    latest = weeks[-1]
    return overall, _ratio(wrong[latest], checked[latest]), latest


def compute(
    postings: Sequence[Posting],
    role_fits: Sequence[RoleFitResult],
    verdicts: Sequence[PostingVerdict],
    events: Sequence[ApplicationEvent],
    evaluations: Sequence[EvaluationRow],
    texts: Texts,
    sorted_out_for_good: int | None,
    run_at: datetime,
) -> Figures:
    judged = judged_from_text(postings, role_fits, texts)
    since = run_at.date() - timedelta(days=WINDOW_DAYS - 1)
    to_decision, decision_to_application = split_days(postings, verdicts, events, since)
    to_shown, shown_to_decision = shown_days(postings, role_fits, verdicts, events, since)
    wrong_share, latest_wrong, week = sample_figures(evaluations)
    recall = None
    if wrong_share is not None and sorted_out_for_good is not None:
        kept = kept_count(verdicts, judged)
        recall = _ratio(kept, kept + wrong_share * sorted_out_for_good)
    recent = [p for p in postings if in_window(p)]
    return Figures(
        run_at=run_at,
        days_to_application=days_to_application(postings, events, since),
        days_to_decision=to_decision,
        days_decision_to_application=decision_to_application,
        days_to_shown=to_shown,
        days_shown_to_decision=shown_to_decision,
        precision=precision(verdicts, judged, last_month(run_at.date())),
        recall=recall,
        without_text=_ratio(sum(p.posting_key not in judged for p in recent), len(recent)),
        sample_wrong=latest_wrong,
        sample_week=week,
    )


def _values(figures: Figures) -> Mapping[str, Decimal | float | None]:
    week = figures.sample_week
    return {
        "days_to_application": figures.days_to_application,
        "days_to_decision": figures.days_to_decision,
        "days_decision_to_application": figures.days_decision_to_application,
        "days_to_shown": figures.days_to_shown,
        "days_shown_to_decision": figures.days_shown_to_decision,
        "precision_ratio": figures.precision,
        "recall_ratio": figures.recall,
        "without_text_ratio": figures.without_text,
        "sample_wrong_ratio": figures.sample_wrong,
        "sample_week_timestamp_seconds": (
            datetime(week.year, week.month, week.day, tzinfo=UTC).timestamp() if week else None
        ),
        "run_timestamp_seconds": figures.run_at.timestamp(),
    }


def _number(name: str, value: Decimal | float) -> str:
    """Whole days and whole percent, so that no count can be derived from a figure."""
    if name.startswith("days_"):
        return f"{value:.0f}"
    if name.endswith("_seconds"):
        return str(int(value))
    return f"{value:.2f}"


def render(figures: Figures) -> str:
    """The figures in the Prometheus text format; missing figures are left out."""
    lines: list[str] = []
    for name, value in _values(figures).items():
        if value is None:
            continue
        lines += [f"# TYPE {PREFIX}{name} gauge", f"{PREFIX}{name} {_number(name, value)}"]
    return "\n".join(lines) + "\n"


def write(path: Path, figures: Figures) -> None:
    path.write_text(render(figures), encoding="utf-8")


def publish(storage: Storage, sorted_out_for_good: int | None, path: str, run_at: datetime) -> None:
    """Write the figures where ``path`` is set; never fails the run, logs counts only."""
    if not path:
        return
    try:
        figures = compute(
            storage.all_postings(),
            storage.all_role_fits(),
            storage.verdicts(),
            storage.application_events(),
            storage.evaluations(),
            Texts.read(storage),
            sorted_out_for_good,
            run_at,
        )
        write(Path(path), figures)
    except Exception:
        log_event("outcome.failed")
        return
    log_event("outcome.written", series=render(figures).count("# TYPE"))
