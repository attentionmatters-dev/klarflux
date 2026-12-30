"""Places named in a location text: one place, or several to choose from (#381).

A listing such as "Fernstadt, Nahstadt" offers a choice of offices. Judging it
by the first one, or by whatever a geocoder makes of the whole text, hides
postings the candidate could work for. ``split_places`` names each office once;
"City, State, Country" stays one place, because the state and the country help
to find it.
"""

from __future__ import annotations

import math
import re

# Locations that name a country, a region or several places, not a workplace.
AREAS = frozenset(
    {
        "deutschland",
        "germany",
        "schweiz",
        "switzerland",
        "österreich",
        "austria",
        "dach",
        "d-a-ch",
        "europa",
        "europe",
        "europäische union",
        "european union",
        "eu",
        "emea",
        "weltweit",
        "worldwide",
        "global",
        "anywhere",
        "bundesweit",
        "deutschlandweit",
        "nationwide",
        "verschiedene arbeitsorte",
        "remote",
        "hybrid",
        "vor ort",
        "on-site",
        "onsite",
        "mehrere standorte",
        "various locations",
        "multiple locations",
        "baden-württemberg",
        "bayern",
        "bavaria",
        "brandenburg",
        "hessen",
        "hesse",
        "mecklenburg-vorpommern",
        "niedersachsen",
        "lower saxony",
        "nordrhein-westfalen",
        "north rhine-westphalia",
        "rheinland-pfalz",
        "rhineland-palatinate",
        "saarland",
        "sachsen",
        "saxony",
        "sachsen-anhalt",
        "saxony-anhalt",
        "schleswig-holstein",
        "thüringen",
        "thuringia",
        "home-office",
        "home office",
        "homeoffice",
    }
)
_MARKER = re.compile(r"\(\s*(vor\s+ort|on[\s-]?site|onsite|in\s+office|hybrid)\s*\)", re.IGNORECASE)
_PARENTHESES = re.compile(r"\([^)]*\)")
_LISTED = re.compile(r"\(([^()]*[,;|/][^()]*)\)")
"""Places listed in parentheses, such as "Deutschland (Fernstadt, Nahstadt)"."""
_BETWEEN = re.compile(
    r"[,;|]|\s+(?:or|oder|and|und)\s+|\s*/\s*(?!(?:main|oder|saale|elbe|[mo])\b)", re.IGNORECASE
)
"""Separators between places; "Frankfurt/Main" and "Frankfurt/Oder" are one place."""
_SPACE = re.compile(r"\s+")


def _name(part: str) -> str:
    return _SPACE.sub(" ", _PARENTHESES.sub(" ", part)).strip(" .").casefold()


def names_place(location: str | None) -> bool:
    """Whether a location names a concrete place, not only countries or regions.

    Text in parentheses, such as a work model marker, is ignored. City-states
    (Berlin, Hamburg, Bremen) count as places.
    """
    plain = _PARENTHESES.sub(" ", location or "")
    parts = (_name(part) for part in re.split(r"[,;]", plain))
    return any(part and part not in AREAS for part in parts)


def listing_place(location: str) -> str | None:
    """The location without its work model marker, or None if nothing is left."""
    place = _MARKER.sub(" ", location).strip(" ,;")
    return place or None


def place_key(place: str) -> str:
    """The cache key of a place: without parentheses, spaces collapsed, case folded."""
    plain = listing_place(place) or place
    words = " ".join(plain.replace("(", " ").replace(")", " ").split())
    return words.strip(" ,;.").casefold()


def split_places(location: str) -> list[str]:
    """The places a location offers, once each; the whole text when it names only one."""
    plain = listing_place(location)
    if plain is None:
        return []
    found: dict[str, str] = {}
    for part in _BETWEEN.split(_LISTED.sub(r", \1,", plain)):
        if _name(part) and _name(part) not in AREAS:
            found.setdefault(place_key(part), part.strip())
    return list(found.values()) if len(found) > 1 else [plain]


# Distance

FASTEST_KM_PER_MINUTE = 130 / 60
"""130 km/h: no drive is faster than the straight line at this speed."""
EARTH_RADIUS_KM = 6371.0


def km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Straight-line distance in km between two (latitude, longitude) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*first, *second))
    a = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def too_far(home: tuple[float, float], place: tuple[float, float], limit: int) -> bool:
    """True when even the straight line takes longer than ``limit`` minutes by car."""
    return km(home, place) / FASTEST_KM_PER_MINUTE > limit
