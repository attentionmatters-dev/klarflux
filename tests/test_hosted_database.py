import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from klarflux.hosted.database import Database, StaleStorageError, record_kinds, records
from klarflux.hosted.records import HostedStorage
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
