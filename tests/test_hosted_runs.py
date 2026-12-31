from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from klarflux.hosted import runs
from klarflux.hosted.database import Database, StaleStorageError
from klarflux.hosted.records import HostedStorage
from klarflux.models import RunStatus
from tests import synthetic
from tests.factories import posting, source

START = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)


def clock() -> Callable[[], datetime]:
    times = iter(START + timedelta(seconds=n) for n in range(1000))
    return lambda: next(times)


@pytest.fixture
def database() -> Database:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    db = Database(engine)
    db.create_tables()
    return db


def test_a_run_stores_its_postings_and_its_row_for_the_user(database: Database) -> None:
    anna = database.invite("anna@example.com")
    ben = database.invite("ben@example.com")
    runs.run_for(database, anna, synthetic.alert_files(), clock(), env={})
    stored, _ = database.load(anna)
    assert len(stored.all_postings()) == 4
    assert len(stored.runs) == 1
    other, _ = database.load(ben)
    assert other.all_postings() == [] and other.runs == []


def test_what_the_user_did_during_the_run_is_kept(database: Database) -> None:
    anna = database.invite("anna@example.com")

    def files() -> Iterable[bytes]:
        with database.session(anna) as storage:
            storage.append_sources([source()])
        yield from synthetic.alert_files()

    runs.run_for(database, anna, files(), clock(), env={})
    stored, _ = database.load(anna)
    assert stored.active_sources() == [source()]
    assert len(stored.all_postings()) == 4
    assert len(stored.runs) == 1


def test_a_failed_run_keeps_its_row(database: Database) -> None:
    anna = database.invite("anna@example.com")

    def broken() -> Iterable[bytes]:
        raise OSError("no files")
        yield b""

    with pytest.raises(OSError):
        runs.run_for(database, anna, broken(), clock(), env={})
    stored, _ = database.load(anna)
    assert [run.status for run in stored.runs] == [RunStatus.FAILED]


def test_every_invited_user_gets_a_run_and_one_failure_stops_no_one(database: Database) -> None:
    anna = database.invite("anna@example.com")
    ben = database.invite("ben@example.com")
    gone = database.invite("gone@example.com")
    database.withdraw_invitation("gone@example.com")

    def files_for(user_id: int) -> Iterable[bytes]:
        if user_id == anna:
            raise OSError("no files")
        return synthetic.alert_files()

    assert runs.run_all(database, files_for, clock(), env={}) == 1
    assert len(database.load(ben)[0].all_postings()) == 4
    assert database.load(gone)[0].runs == []


def test_lists_both_sides_appended_to_are_joined() -> None:
    assert runs._merged([1], [1, 2], [1, 3]) == [1, 3, 2]
    assert runs._merged([1], [1], [1, 3]) == [1, 3]
    assert runs._merged([1], [2], [1]) == [2]
    assert runs._merged([1], [2], [1, 3]) == [2, 3]
    with pytest.raises(StaleStorageError):
        runs._merged([1], [2], [3])


def test_merging_gives_up_when_the_records_keep_changing(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    anna = database.invite("anna@example.com")
    storage = HostedStorage()
    base = runs.snapshot(storage)
    storage.append_postings([posting()])

    def stale(*_: object) -> int:
        raise StaleStorageError("changed")

    monkeypatch.setattr(database, "save", stale)
    with pytest.raises(StaleStorageError):
        runs.merge(database, anna, base, storage)
