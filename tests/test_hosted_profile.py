import pytest
from fastapi.testclient import TestClient

from klarflux.hosted.database import Database
from klarflux.hosted.web import Config, create_app
from klarflux.models import (
    AlertSuggestion,
    NoGo,
    NoGoType,
    RoleName,
    RoleNameOrigin,
    RoleNameStatus,
    RuleStatus,
    latest_role_names,
)
from tests.factories import DAY
from tests.test_hosted_web import ANNA, FORM, TODAY, database  # noqa: F401


def name(text: str, status: RoleNameStatus) -> RoleName:
    return RoleName(name=text, origin=RoleNameOrigin.DISCOVERED, status=status, added_on=DAY)


def no_go(no_go_id: str, status: RuleStatus) -> NoGo:
    return NoGo(
        no_go_id=no_go_id,
        type=NoGoType.SALES,
        statement=f"No sales role ({no_go_id}).",
        status=status,
        added_on=DAY,
        changed_on=DAY,
    )


@pytest.fixture
def client(database: Database) -> TestClient:  # noqa: F811
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    with database.session(anna) as storage:
        storage.append_role_names(
            [
                name("Product Owner", RoleNameStatus.APPROVED),
                name("Delivery Lead", RoleNameStatus.PROPOSED),
                name("Sales Manager", RoleNameStatus.REJECTED),
            ]
        )
        storage.no_gos = [no_go("one", RuleStatus.ACTIVE), no_go("two", RuleStatus.RETIRED)]
    return TestClient(create_app(Config(database, today=lambda: TODAY)))


def statuses(database: Database) -> dict[str, RoleNameStatus]:  # noqa: F811
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    latest = latest_role_names(database.load(anna)[0].role_names())
    return {entry.name: entry.status for entry in latest.values()}


def test_the_page_shows_roles_terms_and_limits(client: TestClient) -> None:
    page = client.get("/profile", headers=ANNA).text
    assert "Delivery Lead" in page
    assert page.count("Product Owner") == 2
    assert "Sales Manager" not in page
    assert "No sales role (one)." in page
    assert "No sales role (two)." not in page


def test_terms_come_from_the_alert_suggestions_of_the_run(
    client: TestClient,
    database: Database,  # noqa: F811
) -> None:
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    with database.session(anna) as storage:
        storage.replace_alert_suggestions(
            [AlertSuggestion(role_name="Product Owner", location="Berlin")]
        )
    assert "Product Owner · Berlin" in client.get("/profile", headers=ANNA).text


def test_a_proposed_role_is_approved_or_rejected(
    client: TestClient,
    database: Database,  # noqa: F811
) -> None:
    form = {"name": "Delivery Lead", "decision": "approve"}
    client.post("/profile/roles/decision", data=form, headers=FORM)
    assert statuses(database)["Delivery Lead"] is RoleNameStatus.APPROVED
    client.post("/profile/roles/decision", data=form | {"decision": "reject"}, headers=FORM)
    assert statuses(database)["Delivery Lead"] is RoleNameStatus.REJECTED


def test_a_role_is_added_once(client: TestClient, database: Database) -> None:  # noqa: F811
    form = {"name": "Agile Coach"}
    client.post("/profile/roles/add", data=form, headers=FORM)
    assert statuses(database)["Agile Coach"] is RoleNameStatus.APPROVED
    assert client.post("/profile/roles/add", data=form, headers=FORM).status_code == 400


@pytest.mark.parametrize(
    "form",
    [{"name": "Nobody", "decision": "approve"}, {"name": "Delivery Lead", "decision": "other"}],
)
def test_an_unknown_role_or_decision_is_refused(client: TestClient, form: dict[str, str]) -> None:
    assert client.post("/profile/roles/decision", data=form, headers=FORM).status_code == 400


def test_an_empty_profile_says_so(database: Database) -> None:  # noqa: F811
    client = TestClient(create_app(Config(database, today=lambda: TODAY)))
    page = client.get("/profile", headers=ANNA).text
    assert "Noch keine Rolle festgelegt." in page
    assert "Noch keine Grenzen festgelegt." in page
