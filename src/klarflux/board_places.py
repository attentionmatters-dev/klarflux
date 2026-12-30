"""The places a job board names for a posting: the first one and all further ones."""

from __future__ import annotations

from collections.abc import Mapping

from klarflux.sanitize import clean_text


def located(value: object, workplace: str | None) -> str | None:
    """A place with the work model the board names, or ``None`` without either."""
    location = clean_text(value) if isinstance(value, str) else ""
    if workplace and workplace not in location:
        location = f"{location} ({workplace})" if location else workplace
    return location or None


def further_places(values: object, workplace: str | None, first: str | None) -> tuple[str, ...]:
    """The further places of a posting, each once and without the first one."""
    found = [
        place
        for value in (values if isinstance(values, list) else [])
        if isinstance(value, str) and value.strip() and (place := located(value, workplace))
    ]
    return tuple(place for place in dict.fromkeys(found) if place != first)


def ashby_locations(job: Mapping[str, object]) -> tuple[str | None, tuple[str, ...]]:
    kind = job.get("workplaceType")
    workplace = str(kind) if kind in ("Remote", "Hybrid") else None
    first = located(job.get("location"), workplace)
    listed = job.get("secondaryLocations")
    others = [
        entry.get("location")
        for entry in (listed if isinstance(listed, list) else [])
        if isinstance(entry, dict)
    ]
    return first, further_places(others, workplace, first)


def lever_locations(job: Mapping[str, object]) -> tuple[str | None, tuple[str, ...]]:
    listed = job.get("categories")
    categories = listed if isinstance(listed, dict) else {}
    workplace = {"remote": "Remote", "hybrid": "Hybrid"}.get(str(job.get("workplaceType")))
    first = located(categories.get("location"), workplace)
    return first, further_places(categories.get("allLocations"), workplace, first)


def recruitee_locations(offer: Mapping[str, object]) -> tuple[str | None, tuple[str, ...]]:
    """The place an offer names, and those of its list, written the same way."""
    first = located(offer.get("location"), None)
    listed = offer.get("locations")
    others = [
        ", ".join(str(entry[key]) for key in ("city", "state", "country") if entry.get(key))
        for entry in (listed if isinstance(listed, list) else [])
        if isinstance(entry, dict)
    ]
    return first, further_places(others, None, first)
