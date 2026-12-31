"""The limits a user sets in a form (spec *Hosted app*, behaviour 3).

A limit is a no-go of the must-have check (ADR-0032). The form keeps three of
them: the pay floor, the highest travel share and the longest drive to the
office. They are active at once, because the user set them (ADR-0008). An empty
field retires the limit. No-gos from elsewhere stay as they are.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from klarflux.hosted.records import HostedStorage
from klarflux.models import NoGo, NoGoType, RuleStatus

SALARY, TRAVEL, PRESENCE = "app-salary", "app-travel", "app-presence"
FORM = (SALARY, TRAVEL, PRESENCE)
MAX_SALARY, MAX_DRIVE_MINUTES = 1_000_000, 600


@dataclass(frozen=True)
class Limits:
    """What the form holds; ``None`` means no limit."""

    home: str | None = None
    salary: int | None = None
    travel: int | None = None
    drive_minutes: int | None = None


def number(text: str, highest: int) -> int | None:
    """A whole number from a form field; an empty field is no limit."""
    text = text.strip()
    if not text:
        return None
    if not text.isdecimal() or not 0 < int(text) <= highest:
        raise ValueError("not a number this field accepts")
    return int(text)


def current(storage: HostedStorage) -> Limits:
    active = {n.no_go_id: n for n in storage.active_no_gos()}
    salary, travel, presence = active.get(SALARY), active.get(TRAVEL), active.get(PRESENCE)
    place = presence or travel
    return Limits(
        home=place.values[0] if place else None,
        salary=salary.limit if salary else None,
        travel=travel.limit if travel else None,
        drive_minutes=presence.drive_minutes if presence else None,
    )


def _wanted(limits: Limits) -> dict[str, dict[str, object]]:
    wanted: dict[str, dict[str, object]] = {}
    if limits.salary is not None:
        wanted[SALARY] = {
            "type": NoGoType.SALARY,
            "limit": limits.salary,
            "statement": f"Gehalt mindestens {limits.salary} EUR im Jahr",
        }
    if (limits.travel is not None or limits.drive_minutes is not None) and not limits.home:
        raise ValueError("travel and drive time need the home place")
    if limits.travel is not None:
        wanted[TRAVEL] = {
            "type": NoGoType.TRAVEL,
            "values": (limits.home,),
            "limit": limits.travel,
            "statement": f"Reisen höchstens {limits.travel} Prozent der Arbeitszeit",
        }
    if limits.drive_minutes is not None:
        wanted[PRESENCE] = {
            "type": NoGoType.PRESENCE,
            "values": (limits.home,),
            "drive_minutes": limits.drive_minutes,
            "statement": f"Fahrt ins Büro höchstens {limits.drive_minutes} Minuten",
        }
    return wanted


def set_limits(storage: HostedStorage, limits: Limits, today: date) -> None:
    """Make the three limits of the form what ``limits`` says."""
    wanted = _wanted(limits)
    known = {n.no_go_id: n for n in storage.no_gos if n.no_go_id in FORM}
    for no_go_id in FORM:
        old, fields = known.get(no_go_id), wanted.get(no_go_id)
        if fields is None and old is None:
            continue
        start = {"no_go_id": no_go_id, "added_on": old.added_on if old else today}
        if fields is None and old is not None:
            new = old.model_copy(update={"status": RuleStatus.RETIRED})
        else:
            new = NoGo.model_validate(
                {**start, **(fields or {}), "status": RuleStatus.ACTIVE, "changed_on": today}
            )
        if old is None:
            storage.no_gos.append(new)
        elif new.model_copy(update={"changed_on": old.changed_on}) != old:
            changed = max(today, old.added_on)
            at = storage.no_gos.index(old)
            storage.no_gos[at] = new.model_copy(update={"changed_on": changed})


def from_form(home: str, salary: str, travel: str, drive_minutes: str) -> Limits:
    """The limits as the form sent them."""
    return Limits(
        home=home.strip() or None,
        salary=number(salary, MAX_SALARY),
        travel=number(travel, 100),
        drive_minutes=number(drive_minutes, MAX_DRIVE_MINUTES),
    )
