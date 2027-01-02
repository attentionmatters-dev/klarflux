"""What the pages of the hosted application show, computed from a user's storage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from klarflux.inbox_records import EVENTS, VERDICTS
from klarflux.models import (
    ApplicationEvent,
    ApplicationStatus,
    Decision,
    PostingVerdict,
    Run,
    SortedOutItem,
    Verdict,
)
from klarflux.storage import InMemoryStorage

DISMISS, ASK, APPLY, READ = "dismiss", "ask", "apply", "read"
CHOICES = (DISMISS, ASK, APPLY, READ)
DECISIONS = {ASK: Decision.ASK_FIRST, APPLY: Decision.APPLY, READ: Decision.READ_FIRST}


@dataclass(frozen=True)
class Entry:
    """One open posting in the list (spec *Hosted app*, behaviour 8)."""

    posting_key: str
    title: str
    employer: str
    location: str | None
    url: str
    found_on: date
    reason: str | None = None
    wildcard: bool = False
    title_only: bool = False
    is_new: bool = False
    running: bool = False


@dataclass(frozen=True)
class Application:
    """A kept posting with its latest state (behaviour 11)."""

    posting_key: str
    title: str
    employer: str
    url: str
    decision: Decision | None
    status: ApplicationStatus | None
    since: date
    note: str | None


def _kept(storage: InMemoryStorage) -> dict[str, PostingVerdict]:
    counting = VERDICTS.counting(storage.verdicts())
    return {key: v for key, v in counting.items() if v.verdict is Verdict.KEEP}


def _employers_with_application(storage: InMemoryStorage) -> set[str]:
    kept = _kept(storage)
    return {p.employer.casefold() for p in storage.all_postings() if p.posting_key in kept}


def open_postings(storage: InMemoryStorage) -> list[Entry]:
    """Postings without a verdict: the shortlist by rank, then postings without text."""
    decided = set(VERDICTS.counting(storage.verdicts()))
    with_text = [
        Entry(
            i.posting_key, i.title, i.employer, i.location, i.url, i.found_on, i.reason, i.wildcard
        )
        for i in sorted(storage.shortlist, key=lambda i: i.rank)
    ]
    title_only = [
        Entry(t.posting_key, t.title, t.employer, t.location, t.url, t.found_on, title_only=True)
        for t in sorted(storage.triage_items(), key=lambda t: t.found_on, reverse=True)
    ]
    entries = [e for e in [*with_text, *title_only] if e.posting_key not in decided]
    latest = max((e.found_on for e in entries), default=None)
    running = _employers_with_application(storage)
    return [
        Entry(
            **{
                **e.__dict__,
                "is_new": e.found_on == latest,
                "running": e.employer.casefold() in running,
            }
        )
        for e in entries
    ]


def applications(storage: InMemoryStorage) -> list[Application]:
    """Kept postings, the most recently changed first."""
    kept = _kept(storage)
    events: dict[str, ApplicationEvent] = EVENTS.counting(storage.application_events())
    rows = []
    for posting in storage.all_postings():
        verdict = kept.get(posting.posting_key)
        if verdict is None:
            continue
        event = events.get(posting.posting_key)
        rows.append(
            Application(
                posting_key=posting.posting_key,
                title=posting.title,
                employer=posting.employer,
                url=posting.url,
                decision=verdict.decision,
                status=event.status if event else None,
                since=event.given_on if event else verdict.given_on,
                note=event.note if event else verdict.reason,
            )
        )
    return sorted(rows, key=lambda a: a.since, reverse=True)


@dataclass(frozen=True)
class Dismissed:
    """A posting the user dismissed, so that the decision can be changed (behaviour 9)."""

    posting_key: str
    title: str
    employer: str
    url: str
    given_on: date
    reason: str | None


def dismissed(storage: InMemoryStorage, limit: int = 50) -> list[Dismissed]:
    """The postings dismissed last, the newest first."""
    counting = VERDICTS.counting(storage.verdicts())
    rows = [
        Dismissed(p.posting_key, p.title, p.employer, p.url, v.given_on, v.reason)
        for p in storage.all_postings()
        if (v := counting.get(p.posting_key)) is not None and v.verdict is Verdict.DISMISS
    ]
    return sorted(rows, key=lambda d: d.given_on, reverse=True)[:limit]


def changeable(storage: InMemoryStorage) -> set[str]:
    """Postings the user may decide on: open, decided before, or sorted out."""
    return (
        {e.posting_key for e in open_postings(storage)}
        | set(VERDICTS.counting(storage.verdicts()))
        | {i.posting_key for i in storage.sorted_out}
    )


def sorted_out(storage: InMemoryStorage) -> list[SortedOutItem]:
    """Postings the system sorted out and the user has not decided on, the newest first
    (behaviour 12)."""
    decided = set(VERDICTS.counting(storage.verdicts()))
    rows = [i for i in storage.sorted_out if i.posting_key not in decided]
    return sorted(rows, key=lambda i: i.found_on, reverse=True)


def latest_runs(storage: InMemoryStorage, limit: int = 10) -> list[Run]:
    """The last runs, the newest first (behaviour 7)."""
    return sorted(storage.runs, key=lambda r: r.started_at, reverse=True)[:limit]


@dataclass(frozen=True)
class DriveTimes:
    """How many places have a drive time and when places were looked up last."""

    places: int = 0
    last: date | None = None
    on_last: int = 0


def drive_times(storage: InMemoryStorage) -> DriveTimes:
    rows = storage.drive_time_rows
    if not rows:
        return DriveTimes()
    last = max(r.looked_up_on for r in rows)
    on_last = sum(r.looked_up_on == last for r in rows)
    return DriveTimes(len({r.place for r in rows}), last, on_last)


def verdict_for(choice: str, posting_key: str, text: str | None, today: date) -> PostingVerdict:
    """The verdict one of the three choices of the list stands for (behaviour 9)."""
    if choice not in CHOICES:
        raise ValueError("unknown choice")
    return PostingVerdict(
        posting_key=posting_key,
        given_on=today,
        verdict=Verdict.DISMISS if choice == DISMISS else Verdict.KEEP,
        reason=(text or "").strip() or None,
        taken_over_on=today,
        decision=DECISIONS.get(choice),
    )


def event_for(status: str, posting_key: str, note: str | None, today: date) -> ApplicationEvent:
    """An application event the user records for a kept posting (behaviour 11)."""
    return ApplicationEvent(
        posting_key=posting_key,
        given_on=today,
        status=ApplicationStatus(status),
        note=(note or "").strip() or None,
        taken_over_on=today,
    )
