"""Records only the hosted application keeps, next to the records of the run.

The run reads posting texts from the sources and keeps none. A posting found
with its title only has no text to read, so the user pastes it in before
applying (spec *Hosted app*, behaviour 9). The employer check is kept per
employer and reused for 90 days (behaviour 10). The entries of the CV are what
the user confirmed of the uploaded CV (behaviour 2). Every decision of the user
is kept with what the system said about the posting then (behaviour 15).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints

from klarflux.models import Record, RoleFit, Text, Url
from klarflux.storage import InMemoryStorage

MAX_POSTING_TEXT = 40_000
MAX_CV_EXPERIENCE = 8_000

PostingText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_POSTING_TEXT)
]


class PastedText(Record):
    """The text of a posting as the user pasted it in."""

    posting_key: Text
    text: PostingText
    pasted_on: date


class Reputation(StrEnum):
    """What the reviews of an employer say. Information, never a filter (P9)."""

    UNREMARKABLE = "unremarkable"
    CRITICAL_VOICES = "critical_voices"
    PREDOMINANTLY_CRITICAL = "predominantly_critical"
    UNKNOWN = "unknown"


class EmployerCheck(Record):
    """What a web search found about an employer's reputation (ADR-0028)."""

    employer: Text
    checked_on: date
    reputation: Reputation
    summary: Text
    links: tuple[Url, ...] = ()


class CvStatus(StrEnum):
    """Whether the user has looked at an entry of the CV (ADR-0008)."""

    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    REMOVED = "removed"


class CvEntry(Record):
    """One station of the user's CV with what the user did there."""

    number: int
    station: Text
    period: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    experience: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_CV_EXPERIENCE)
    ]
    status: CvStatus
    changed_on: date


class Shown(StrEnum):
    """Where a posting stood when the user decided on it."""

    LIST = "list"
    TITLE_ONLY = "title_only"
    SORTED_OUT = "sorted_out"
    DECIDED = "decided"


class DismissReason(StrEnum):
    """Why the user dismissed a posting, in a form that can be counted."""

    ROLE = "role"
    LEVEL = "level"
    PLACE = "place"
    EMPLOYER = "employer"
    TERMS = "terms"
    OTHER = "other"


class DecisionRecord(Record):
    """One decision of the user and what the system said about the posting then.

    Only appended and never rewritten, so a changed decision stands after the
    one it changed. Version 1 keeps the record and does not learn from it.
    ``prompt_version`` is the role fit prompt of the application at that
    moment; the assessment itself names its model and profile version.
    """

    posting_key: Text
    decided_on: date
    choice: Text
    reason_code: DismissReason | None = None
    reason: Text | None = None
    shown: Shown
    rank: int | None = None
    listed: int | None = None
    """How many postings the list held, so that a rank can be read."""
    fit: RoleFit | None = None
    said: Text | None = None
    wildcard: bool = False
    exclusion: Text | None = None
    model: Text | None = None
    profile_version: Text | None = None
    prompt_version: int
    rules: Text
    """Digest of the active rules and no-gos (:func:`klarflux.hosted.decisions.rules_digest`)."""


def employer_key(employer: str) -> str:
    return " ".join(employer.casefold().split())


MAX_ROLE_PROFILE = 20_000


class RoleProfile(Record):
    """The role profile as the user saved it; the one saved last counts."""

    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_ROLE_PROFILE)]
    saved_on: date


@dataclass
class HostedStorage(InMemoryStorage):
    """The storage of one user of the hosted application."""

    pasted_texts: list[PastedText] = field(default_factory=list)
    employer_checks: list[EmployerCheck] = field(default_factory=list)
    cv_entries: list[CvEntry] = field(default_factory=list)
    decisions: list[DecisionRecord] = field(default_factory=list)
    role_profiles: list[RoleProfile] = field(default_factory=list)

    def latest_employer_checks(self) -> dict[str, EmployerCheck]:
        """The check done last per employer, by :func:`employer_key`."""
        return {employer_key(c.employer): c for c in self.employer_checks}

    def append_employer_checks(self, checks: list[EmployerCheck]) -> None:
        self.employer_checks.extend(checks)

    def pasted_text(self, posting_key: str) -> PastedText | None:
        """The text pasted last for a posting."""
        found = [t for t in self.pasted_texts if t.posting_key == posting_key]
        return found[-1] if found else None

    def append_pasted_texts(self, texts: list[PastedText]) -> None:
        self.pasted_texts.extend(texts)
