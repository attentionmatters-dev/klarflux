"""The role profile of a user of the hosted application (spec *Hosted app*, behaviour 3).

The steps of a run that judge a posting read the role profile as a document
(``klarflux.role_fit.profile_and_model``). In the hosted application the user
keeps it in the application, and the run reads it from the user's records. Every
saved text is kept; the one saved last counts. The text is the user's own and
appears in no log (P8).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date

from klarflux.google_drive import Document
from klarflux.hosted.records import HostedStorage, RoleProfile

DOCUMENT_ID = "hosted"
"""Stands for the user's role profile where a step asks for a document."""
LIVE_SINCE = "2027-01-01"


def current(storage: HostedStorage) -> str:
    """The role profile as saved last, or an empty text."""
    return storage.role_profiles[-1].text if storage.role_profiles else ""


def saved_on(storage: HostedStorage) -> date | None:
    """The day the current role profile was saved, or nothing without one."""
    return storage.role_profiles[-1].saved_on if storage.role_profiles else None


def save(storage: HostedStorage, text: str, today: date) -> None:
    """Keep ``text`` as the role profile; an unchanged text is not saved again."""
    profile = RoleProfile(text=text, saved_on=today)
    if profile.text != current(storage):
        storage.role_profiles.append(profile)


def reader(storage: HostedStorage) -> Callable[[str], Document]:
    """Reads the user's role profile in place of a document of a drive."""

    def read(_document_id: str) -> Document:
        saved = len(storage.role_profiles)
        return Document(text=current(storage), version=f"saved-{saved}")

    return read


def environment(env: Mapping[str, str]) -> dict[str, str]:
    """``env`` for a step that reads the role profile from the user's records.

    The must-have check of the hosted application starts with the day the
    application went live, unless the environment names another day.
    """
    return {"KLARFLUX_MUST_HAVE_SINCE": LIVE_SINCE, **env, "KLARFLUX_ROLE_PROFILE_ID": DOCUMENT_ID}
