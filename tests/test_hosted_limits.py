from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from klarflux.hosted import limits
from klarflux.hosted.database import Database
from klarflux.hosted.records import HostedStorage
from klarflux.hosted.web import Config, create_app
from klarflux.models import NoGoType, RuleStatus
from tests.test_hosted_profile import no_go
from tests.test_hosted_web import ANNA, FORM, TODAY, database  # noqa: F401

FULL = {"home": " Musterstadt ", "drive_minutes": "45", "travel": "20", "salary": "90000"}


@pytest.fixture
def client(database: Database) -> TestClient:  # noqa: F811
    return TestClient(create_app(Config(database, today=lambda: TODAY)))


def stored(database: Database) -> HostedStorage:  # noqa: F811
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    return database.load(anna)[0]


def test_the_form_sets_three_active_limits(client: TestClient, database: Database) -> None:  # noqa: F811
    assert client.post("/profile/limits", data=FULL, headers=FORM).status_code == 200
    by_type = {n.type: n for n in stored(database).active_no_gos()}
    assert by_type[NoGoType.SALARY].limit == 90000
    assert (by_type[NoGoType.TRAVEL].limit, by_type[NoGoType.TRAVEL].values) == (
        20,
        ("Musterstadt",),
    )
    assert by_type[NoGoType.PRESENCE].drive_minutes == 45
    assert by_type[NoGoType.PRESENCE].added_on == TODAY
    page = client.get("/profile", headers=ANNA).text
    assert 'value="Musterstadt"' in page and 'value="90000"' in page
    assert "Weitere Grenzen" not in page


def test_an_empty_field_retires_its_limit_and_keeps_other_no_gos(
    client: TestClient,
    database: Database,  # noqa: F811
) -> None:
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    with database.session(anna) as storage:
        storage.no_gos = [no_go("one", RuleStatus.ACTIVE)]
    client.post("/profile/limits", data=FULL, headers=FORM)
    client.post("/profile/limits", data={"salary": "95000"}, headers=FORM)
    status = {n.no_go_id: n.status for n in stored(database).no_gos}
    assert status == {
        "one": RuleStatus.ACTIVE,
        limits.SALARY: RuleStatus.ACTIVE,
        limits.TRAVEL: RuleStatus.RETIRED,
        limits.PRESENCE: RuleStatus.RETIRED,
    }
    assert limits.current(stored(database)) == limits.Limits(salary=95000)
    assert "Weitere Grenzen" in client.get("/profile", headers=ANNA).text


def test_a_changed_limit_keeps_its_first_day_and_an_unchanged_one_its_date() -> None:
    storage = HostedStorage()
    limits.set_limits(storage, limits.Limits(salary=80000), TODAY)
    later = TODAY + timedelta(days=3)
    limits.set_limits(storage, limits.Limits(salary=80000), later)
    assert storage.no_gos[0].changed_on == TODAY
    limits.set_limits(storage, limits.Limits(salary=85000), later)
    (salary,) = storage.no_gos
    assert (salary.limit, salary.added_on, salary.changed_on) == (85000, TODAY, later)
    limits.set_limits(storage, limits.Limits(), later)
    limits.set_limits(storage, limits.Limits(salary=70000), later)
    assert [n.status for n in storage.no_gos] == [RuleStatus.ACTIVE]


@pytest.mark.parametrize(
    "form",
    [
        {"salary": "viel"},
        {"salary": "0"},
        {"travel": "101"},
        {"drive_minutes": "45"},
        {"travel": "20"},
        {"salary": "-5"},
    ],
)
def test_a_value_the_form_cannot_use_is_refused(
    client: TestClient,
    database: Database,  # noqa: F811
    form: dict[str, str],
) -> None:
    assert client.post("/profile/limits", data=form, headers=FORM).status_code == 400
    assert stored(database).no_gos == []
