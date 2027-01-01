"""The inbox for the owner's job alerts and the one route a program calls."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from klarflux.alerts import extract
from klarflux.hosted import alert_inbox
from klarflux.hosted.alert_pages import PATH
from klarflux.hosted.database import Database
from klarflux.hosted.web import Config, create_app
from tests import synthetic
from tests.test_hosted_web import ANNA, TODAY, database

__all__ = ["database"]

TOKEN = "t" * 40
KEY = {"authorization": f"Bearer {TOKEN}"}


def inbox(database: Database, **overrides: object) -> TestClient:
    settings: dict[str, object] = {"alerts_token": TOKEN, "alerts_user": "anna@example.com"}
    config = Config(database, today=lambda: TODAY, **{**settings, **overrides})  # type: ignore[arg-type]
    return TestClient(create_app(config))


def users(database: Database) -> tuple[int, int]:
    anna, ben = database.invited_users()
    return anna, ben


def test_a_delivered_message_is_kept_once_and_read_by_the_run(database: Database) -> None:
    anna, ben = users(database)
    first, second, *_ = synthetic.alert_files()
    assert alert_inbox.accept(database, anna, first, TODAY)
    assert not alert_inbox.accept(database, anna, first, TODAY)
    assert alert_inbox.accept(database, anna, second, TODAY)
    assert alert_inbox.files(database, ben) == []
    kept = alert_inbox.files(database, anna)
    assert sorted(kept) == sorted([first, second])
    assert extract(kept).files == 2


def test_messages_leave_after_the_retention_period(database: Database) -> None:
    anna, _ = users(database)
    first, second, *_ = synthetic.alert_files()
    alert_inbox.accept(database, anna, first, TODAY)
    later = TODAY + timedelta(days=alert_inbox.RETENTION_DAYS + 1)
    alert_inbox.accept(database, anna, second, later)
    assert alert_inbox.files(database, anna) == [second]


def test_only_a_message_of_the_export_is_kept(database: Database) -> None:
    anna, _ = users(database)
    for raw in (b"not json", json.dumps({"message_id": "x"}).encode()):
        with pytest.raises(ValidationError):
            alert_inbox.accept(database, anna, raw, TODAY)
    assert alert_inbox.files(database, anna) == []


def test_a_full_inbox_takes_no_more(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    anna, _ = users(database)
    first, second, *_ = synthetic.alert_files()
    monkeypatch.setattr(alert_inbox, "MAX_KEPT", 1)
    alert_inbox.accept(database, anna, first, TODAY)
    with pytest.raises(alert_inbox.InboxFullError):
        alert_inbox.accept(database, anna, second, TODAY)


def test_removing_a_user_removes_the_messages(database: Database) -> None:
    anna, _ = users(database)
    alert_inbox.accept(database, anna, synthetic.alert_files()[0], TODAY)
    database.delete_user(anna)
    assert alert_inbox.files(database, anna) == []


def test_the_route_takes_a_message_with_the_token_and_without_a_sign_in(
    database: Database,
) -> None:
    anna, _ = users(database)
    message = synthetic.alert_files()[0]
    client = inbox(database)
    assert client.post(PATH, content=message, headers=KEY).status_code == 201
    assert client.post(PATH, content=message, headers=KEY).status_code == 200
    assert alert_inbox.files(database, anna) == [message]


@pytest.mark.parametrize(
    "headers",
    [{}, {"authorization": "Bearer wrong"}, {"authorization": TOKEN}, ANNA],
)
def test_without_the_token_nothing_is_taken(database: Database, headers: dict[str, str]) -> None:
    anna, _ = users(database)
    answer = inbox(database).post(PATH, content=synthetic.alert_files()[0], headers=headers)
    assert answer.status_code == 401
    assert answer.content == b""
    assert alert_inbox.files(database, anna) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"alerts_token": None},
        {"alerts_user": None},
        {"alerts_token": "short"},
        {"alerts_user": "stranger@example.com"},
    ],
)
def test_without_its_configuration_the_route_does_not_exist(
    database: Database, overrides: dict[str, object]
) -> None:
    headers = {"authorization": f"Bearer {overrides.get('alerts_token', TOKEN)}"}
    answer = inbox(database, **overrides).post(
        PATH, content=synthetic.alert_files()[0], headers=headers
    )
    assert answer.status_code == 404


def test_the_route_refuses_what_is_too_long_or_no_message(database: Database) -> None:
    anna, _ = users(database)
    client = inbox(database)
    too_long = b"x" * (alert_inbox.MAX_BYTES + 1)
    assert client.post(PATH, content=too_long, headers=KEY).status_code == 413
    assert client.post(PATH, content=b"{}", headers=KEY).status_code == 422
    assert alert_inbox.files(database, anna) == []


def test_the_route_gives_nothing_out(database: Database) -> None:
    client = inbox(database)
    assert client.get(PATH, headers={**KEY, **ANNA}).status_code == 405
    answer = client.post(PATH, content=synthetic.alert_files()[0], headers=KEY)
    assert answer.content == b""
