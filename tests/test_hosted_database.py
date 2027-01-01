import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from klarflux.hosted.database import Database, StaleStorageError, record_kinds, records
from klarflux.hosted.records import HostedStorage
from klarflux.models import Posting
from klarflux.storage import StorageError
from tests.factories import posting, rule, run, source


@pytest.fixture
def database() -> Database:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    db = Database(engine)
    db.create_tables()
    return db


def test_every_list_of_the_storage_has_a_record_model() -> None:
    kinds = record_kinds()
    assert kinds["postings"].__name__ == "Posting"
    assert set(kinds) == set(vars(HostedStorage()))


def test_records_survive_saving_and_loading(database: Database) -> None:
    user = database.invite("anna@example.com")
    with database.session(user) as storage:
        storage.append_sources([source()])
        storage.append_postings([posting()])
        storage.append_run(run())
        storage.rules.append(rule())
    loaded, version = database.load(user)
    assert version == 1
    assert loaded.all_postings() == [posting()]
    assert loaded.active_sources() == [source()]
    assert loaded.active_rules() == [rule()]
    assert loaded.runs == [run()]


def test_rules_of_the_storage_hold_across_sessions(database: Database) -> None:
    user = database.invite("anna@example.com")
    with database.session(user) as storage:
        storage.append_postings([posting()])
    with pytest.raises(StorageError), database.session(user) as storage:
        storage.append_postings([posting()])
    assert len(database.load(user)[0].all_postings()) == 1


def test_a_failed_block_saves_nothing(database: Database) -> None:
    user = database.invite("anna@example.com")
    with pytest.raises(RuntimeError), database.session(user) as storage:
        storage.append_postings([posting()])
        raise RuntimeError("stop")
    assert database.load(user) == (HostedStorage(), 0)


def test_users_see_only_their_own_records(database: Database) -> None:
    anna = database.invite("anna@example.com")
    ben = database.invite("ben@example.com")
    with database.session(anna) as storage:
        storage.append_postings([posting()])
    assert database.load(ben)[0].all_postings() == []
    with database.session(ben) as storage:
        storage.append_postings([posting()])
    assert len(database.load(anna)[0].all_postings()) == 1


def test_replaced_and_emptied_lists_are_stored(database: Database) -> None:
    user = database.invite("anna@example.com")
    with database.session(user) as storage:
        storage.append_sources([source(), source(source_id="second")])
    with database.session(user) as storage:
        storage.sources = [source(source_id="second")]
    assert database.load(user)[0].source_ids() == {"second"}
    with database.session(user) as storage:
        storage.sources = []
    assert database.load(user)[0].all_sources() == []


def test_the_second_of_two_writers_has_to_load_again(database: Database) -> None:
    user = database.invite("anna@example.com")
    first, version = database.load(user)
    second, same_version = database.load(user)
    first.append_sources([source()])
    second.append_postings([posting()])
    database.save(user, first, version)
    with pytest.raises(StaleStorageError):
        database.save(user, second, same_version)
    assert database.load(user)[0].all_postings() == []


def test_only_invited_addresses_get_in(database: Database) -> None:
    user = database.invite(" Anna@Example.com ")
    assert database.invited_user("anna@example.com") == user
    assert database.invited_user("stranger@example.com") is None
    database.withdraw_invitation("anna@example.com")
    assert database.invited_user("anna@example.com") is None
    assert database.invite("anna@example.com") == user
    assert database.invited_user("ANNA@example.com") == user


def test_deleting_a_user_removes_all_their_records(database: Database) -> None:
    anna = database.invite("anna@example.com")
    ben = database.invite("ben@example.com")
    for user in (anna, ben):
        with database.session(user) as storage:
            storage.append_postings([posting()])
    database.delete_user(anna)
    with pytest.raises(StorageError):
        database.load(anna)
    with database.engine.connect() as connection:
        owners = set(connection.execute(select(records.c.user_id)).scalars())
    assert owners == {ben}


def numbered(n: int) -> Posting:
    key = f"https://jobs.example.com/acme/{n}"
    return posting(posting_key=key, url=key)


def test_unchanged_records_are_not_read_again(database: Database) -> None:
    user = database.invite("a@example.org")
    with database.session(user) as storage:
        storage.append_postings([numbered(1)])
    first, version = database.load(user)
    second, _ = database.load(user)
    assert second.postings[0] is first.postings[0]
    first.postings.clear()
    assert len(database.load(user)[0].postings) == 1
    other = Database(database.engine)
    with other.session(user) as storage:
        storage.append_postings([numbered(2)])
    assert len(database.load(user)[0].postings) == 2
    assert database.load(user)[1] == version + 1


def test_added_rows_are_written_without_the_rows_before(database: Database) -> None:
    user = database.invite("a@example.org")
    with database.session(user) as storage:
        storage.append_postings([numbered(1), numbered(2)])
    with database.session(user) as storage:
        storage.append_postings([numbered(3)])
    fresh = Database(database.engine).load(user)[0]
    assert [p.posting_key for p in fresh.postings] == [numbered(n).posting_key for n in (1, 2, 3)]
    with database.session(user) as storage:
        del storage.postings[0]
    fresh = Database(database.engine).load(user)[0]
    assert [p.posting_key for p in fresh.postings] == [numbered(n).posting_key for n in (2, 3)]
