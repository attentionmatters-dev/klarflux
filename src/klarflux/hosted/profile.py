"""The search profile of a user in the hosted application (spec *Hosted app*, behaviour 3 and 4).

Role names are what Klarflux searches for; a name found by the system is only a
proposal until the user approves it (ADR-0008). The search terms for job alerts
follow from the approved names. The limits are the user's active no-gos.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from klarflux.hosted.records import HostedStorage
from klarflux.models import (
    NoGo,
    RoleName,
    RoleNameOrigin,
    RoleNameStatus,
    latest_role_names,
)

DECISIONS = {"approve": RoleNameStatus.APPROVED, "reject": RoleNameStatus.REJECTED}


@dataclass(frozen=True)
class SearchProfile:
    """What the page shows."""

    approved: list[RoleName]
    proposed: list[RoleName]
    terms: list[tuple[str, str | None]]
    """A role name and a place to enter as a job alert; without a place, anywhere."""
    limits: list[NoGo]


def search_profile(storage: HostedStorage) -> SearchProfile:
    latest = sorted(latest_role_names(storage.role_names()).values(), key=lambda n: n.key())
    approved = [n for n in latest if n.status is RoleNameStatus.APPROVED]
    suggested: list[tuple[str, str | None]] = [
        (s.role_name, s.location) for s in storage.alert_suggestions
    ]
    return SearchProfile(
        approved=approved,
        proposed=[n for n in latest if n.status is RoleNameStatus.PROPOSED],
        terms=suggested or [(n.name, None) for n in approved],
        limits=storage.active_no_gos(),
    )


def decide(storage: HostedStorage, name: str, decision: str, today: date) -> None:
    """Approve or reject a role name; the entry is appended and the latest one counts."""
    latest = latest_role_names(storage.role_names())
    known = next((n for n in latest.values() if n.name == name), None)
    if known is None or decision not in DECISIONS:
        raise ValueError("not a role name of this user")
    changed = {"status": DECISIONS[decision], "added_on": max(today, known.added_on)}
    storage.append_role_names([known.model_copy(update=changed)])


def add(storage: HostedStorage, name: str, today: date) -> None:
    """Add a role name the user names; it is approved because the user said so."""
    entry = RoleName(
        name=name, origin=RoleNameOrigin.SEED, status=RoleNameStatus.APPROVED, added_on=today
    )
    if entry.key() in latest_role_names(storage.role_names()):
        raise ValueError("this role name is already known")
    storage.append_role_names([entry])
