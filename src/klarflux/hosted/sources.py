"""The sources of a user in the hosted application (spec *Hosted app*, behaviour 5).

The user switches public sources on and off and adds an employer's public job
board by its address in the browser. Job alerts by e-mail are shown and cannot
be switched here (behaviour 6).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from klarflux import ats_board
from klarflux.hosted.records import HostedStorage
from klarflux.models import Source, SourceStatus, SourceType

SWITCHABLE = (SourceStatus.ACTIVE, SourceStatus.PAUSED)
LABEL = re.compile(r"^[A-Za-z0-9._-]+$")
SUBDOMAIN = {"jobs.personio.de": "personio", "jobs.personio.com": "personio"}
PATH = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
}


@dataclass(frozen=True)
class Row:
    """One source as the page shows it."""

    source_id: str
    name: str
    type: SourceType
    status: SourceStatus
    reason: str | None
    failed: bool
    switchable: bool


def rows(storage: HostedStorage) -> list[Row]:
    """The user's sources, the active ones first; removed ones are left out."""
    failed = {r.source_id for r in storage.status_rows if r.warning == "failed"}
    shown = [s for s in storage.sources if s.status is not SourceStatus.REMOVED]
    return [
        Row(
            source_id=s.source_id,
            name=s.name or s.address,
            type=s.type,
            status=s.status,
            reason=s.status_reason,
            failed=s.source_id in failed,
            switchable=s.type is not SourceType.EMAIL_ALERT and s.status in SWITCHABLE,
        )
        for s in sorted(shown, key=lambda s: (s.status is not SourceStatus.ACTIVE, s.source_id))
    ]


def switch(storage: HostedStorage, source_id: str, active: bool, today: date) -> None:
    """Switch a public source on or off."""
    for index, source in enumerate(storage.sources):
        if source.source_id == source_id:
            if source.type is SourceType.EMAIL_ALERT or source.status not in SWITCHABLE:
                break
            status = SourceStatus.ACTIVE if active else SourceStatus.PAUSED
            changed = {"status": status, "changed_on": max(today, source.added_on)}
            storage.sources[index] = source.model_copy(update=changed)
            return
    raise ValueError("not a source that can be switched")


def board_address(url: str) -> str | None:
    """``provider:board`` for the address of a public job board, if Klarflux can read it."""
    parts = urlsplit(url.strip() if "://" in url else f"https://{url.strip()}")
    host = (parts.hostname or "").lower()
    first = parts.path.strip("/").split("/")[0]
    label, _, rest = host.partition(".")
    if host in PATH:
        provider, board = PATH[host], first
    elif rest in SUBDOMAIN:
        provider, board = SUBDOMAIN[rest], label
    elif rest == "recruitee.com":
        provider, board = "recruitee", label
    else:
        return None
    address = f"{provider}:{board}"
    return address if LABEL.match(board) and ats_board.board_url(address) else None


def add_board(storage: HostedStorage, name: str, url: str, today: date) -> None:
    """Add an employer's public job board; it is read from the next run on."""
    address = board_address(url)
    if address is None:
        raise ValueError("not a job board Klarflux can read")
    if any(s.address == address for s in storage.sources):
        raise ValueError("this job board is already a source")
    source = Source(
        source_id=_free_id(storage, address),
        type=SourceType.ATS_BOARD,
        address=address,
        status=SourceStatus.ACTIVE,
        added_on=today,
        changed_on=today,
        name=name,
        full_text=True,
    )
    storage.append_sources([source])


def _free_id(storage: HostedStorage, address: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", address.lower()).strip("-")[:56]
    taken = storage.source_ids()
    return next(c for c in [base, *(f"{base}-{n}" for n in range(2, 99))] if c not in taken)
