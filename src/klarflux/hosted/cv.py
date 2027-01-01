"""The CV of a user in the hosted application (spec *Hosted app*, behaviour 2).

The user uploads a CV as PDF. A splitter proposes stations and experiences; the
user corrects, confirms or removes each one. Only confirmed entries are used for
the search profile and for judging postings (ADR-0003, ADR-0008). The uploaded
file itself is not kept.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from klarflux.hosted.records import CvEntry, CvStatus, HostedStorage

MAX_PDF_BYTES = 2_000_000
MAX_CV_TEXT = 40_000
DECISIONS = {"confirm": CvStatus.CONFIRMED, "remove": CvStatus.REMOVED}


@dataclass(frozen=True)
class Draft:
    """One station of a CV as a splitter found it."""

    station: str
    period: str
    experience: str


class Splitter(Protocol):
    """Splits the text of a CV into stations; the hosted application uses a model for it."""

    def split(self, text: str) -> list[Draft]: ...


def pdf_text(data: bytes) -> str:
    """The text of a PDF; a file that is too large, unreadable or without text is refused."""
    if not data or len(data) > MAX_PDF_BYTES:
        raise ValueError("not a CV of a usable size")
    try:
        pages = PdfReader(io.BytesIO(data)).pages
        text = "\n".join(page.extract_text() or "" for page in pages).strip()
    except (PyPdfError, ValueError, KeyError, OSError):
        raise ValueError("not a readable PDF") from None
    if not text:
        raise ValueError("the PDF holds no text")
    return text[:MAX_CV_TEXT]


def shown(storage: HostedStorage) -> list[CvEntry]:
    """What the page shows: everything the user has not removed, in the order of the CV."""
    return [e for e in storage.cv_entries if e.status is not CvStatus.REMOVED]


def confirmed(storage: HostedStorage) -> list[CvEntry]:
    """The entries that may be used."""
    return [e for e in storage.cv_entries if e.status is CvStatus.CONFIRMED]


def propose(storage: HostedStorage, drafts: list[Draft], today: date) -> None:
    """Take the split of a new upload: confirmed entries stay, open proposals are replaced."""
    if not drafts:
        raise ValueError("the split found no station")
    kept = [e for e in storage.cv_entries if e.status is not CvStatus.PROPOSED]
    first = max((e.number for e in storage.cv_entries), default=0) + 1
    new = [
        CvEntry(
            number=number,
            station=draft.station,
            period=draft.period,
            experience=draft.experience,
            status=CvStatus.PROPOSED,
            changed_on=today,
        )
        for number, draft in enumerate(drafts, start=first)
    ]
    storage.cv_entries[:] = kept + new


def _replace(storage: HostedStorage, number: int, **changes: object) -> None:
    for index, entry in enumerate(storage.cv_entries):
        if entry.number == number and entry.status is not CvStatus.REMOVED:
            values = entry.model_dump() | changes
            storage.cv_entries[index] = CvEntry.model_validate(values)
            return
    raise ValueError("not an entry of this user")


def decide(storage: HostedStorage, number: int, decision: str, today: date) -> None:
    """Confirm or remove an entry."""
    if decision not in DECISIONS:
        raise ValueError("not a decision")
    _replace(storage, number, status=DECISIONS[decision], changed_on=today)


def correct(
    storage: HostedStorage, number: int, station: str, period: str, experience: str, today: date
) -> None:
    """Save the user's wording of an entry; what the user wrote is confirmed."""
    _replace(
        storage,
        number,
        station=station,
        period=period,
        experience=experience,
        status=CvStatus.CONFIRMED,
        changed_on=today,
    )
