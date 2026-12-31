"""Runs of the hosted application: one run per invited user (ADR-0039).

A run works on the user's storage like every run (P6): the storage is loaded,
the run of ``klarflux.run`` works on it, and the result is saved. A run takes
minutes, and the user may decide on postings meanwhile. So the result is not
saved over the user's records: what the run changed is merged into the records
as they are when the run ends. Logs counts only (P8).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from klarflux.hosted.database import Database, StaleStorageError, record_kinds
from klarflux.hosted.records import HostedStorage
from klarflux.logging import log_error, log_event
from klarflux.posting_texts import Reader
from klarflux.run import Factory, run_and_log
from klarflux.run_log import now

Lists = dict[str, list[Any]]
ATTEMPTS = 3


def snapshot(storage: HostedStorage) -> Lists:
    """The lists of the storage as they are now."""
    return {kind: list(getattr(storage, kind)) for kind in record_kinds()}


def _merged(base: list[Any], mine: list[Any], theirs: list[Any]) -> list[Any]:
    """One list after both the run (``mine``) and the user (``theirs``) worked on ``base``."""
    if mine == base:
        return theirs
    if theirs == base:
        return mine
    if mine[: len(base)] == base:
        return [*theirs, *mine[len(base) :]]
    if theirs[: len(base)] == base:
        return [*mine, *theirs[len(base) :]]
    raise StaleStorageError("the run and the user rewrote the same list")


def merge(database: Database, user_id: int, base: Lists, storage: HostedStorage) -> None:
    """Save what changed in ``storage`` since ``base`` into the user's current records."""
    mine = snapshot(storage)
    for attempt in range(ATTEMPTS):
        current, version = database.load(user_id)
        for kind, theirs in snapshot(current).items():
            setattr(current, kind, _merged(base[kind], mine[kind], theirs))
        try:
            database.save(user_id, current, version)
        except StaleStorageError:
            if attempt == ATTEMPTS - 1:
                raise
        else:
            return


def run_for(
    database: Database,
    user_id: int,
    files: Iterable[bytes],
    clock: Callable[[], datetime] = now,
    texts: Reader | None = None,
    env: Mapping[str, str] | None = None,
    **factories: Factory | None,
) -> None:
    """Run once for one user; the row of the run log is kept also when the run fails."""
    storage, _ = database.load(user_id)
    base = snapshot(storage)
    try:
        run_and_log(files, storage, clock, texts, env, **factories)
    finally:
        merge(database, user_id, base, storage)


def run_all(
    database: Database,
    files_for: Callable[[int], Iterable[bytes]],
    clock: Callable[[], datetime] = now,
    texts: Reader | None = None,
    env: Mapping[str, str] | None = None,
    **factories: Factory | None,
) -> int:
    """Run once for every invited user; one user's failure does not stop the others.

    Returns the number of failed runs.
    """
    users = database.invited_users()
    failed = 0
    for user_id in users:
        try:
            run_for(database, user_id, files_for(user_id), clock, texts, env, **factories)
        except Exception as failure:
            failed += 1
            log_error("hosted.run.failed", failure)
    log_event("hosted.runs", users=len(users), failed=failed)
    return failed
