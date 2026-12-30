import pytest
from fastapi.testclient import TestClient

from klarflux.hosted import sources
from klarflux.hosted.database import Database
from klarflux.hosted.web import Config, create_app
from klarflux.models import SourceActivity, SourceStatus, SourceType
from tests.factories import DAY, source
from tests.test_hosted_web import ANNA, FORM, TODAY, database  # noqa: F401

BOARD = {"source_id": "acme-board", "type": "ats_board", "address": "lever:acme", "name": "Acme"}


@pytest.fixture
def client(database: Database) -> TestClient:  # noqa: F811
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    with database.session(anna) as storage:
        storage.append_sources(
            [
                source(),
                source(**BOARD),
                source(source_id="gone", status="removed"),
                source(source_id="odd", status="not_supported", status_reason="No feed."),
            ]
        )
        storage.status_rows = [
            SourceActivity(
                source_id="acme-board",
                type=SourceType.ATS_BOARD,
                checked_on=DAY,
                new_this_run=0,
                active_days=0,
                warning="failed",
            )
        ]
    return TestClient(create_app(Config(database, today=lambda: TODAY)))


def status(database: Database, source_id: str) -> SourceStatus:  # noqa: F811
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    found = [s for s in database.load(anna)[0].sources if s.source_id == source_id]
    return found[0].status


def test_the_page_lists_the_sources_and_marks_a_failed_one(client: TestClient) -> None:
    page = client.get("/sources", headers=ANNA).text
    assert "Acme" in page
    assert "Letzter Abruf fehlgeschlagen" in page
    assert "klarflux/example-alert" in page
    assert "No feed." in page
    assert 'value="gone"' not in page
    assert page.count('action="/sources/switch"') == 1


def test_a_public_source_is_switched_off_and_on(
    client: TestClient,
    database: Database,  # noqa: F811
) -> None:
    form = {"source_id": "acme-board", "to": "off"}
    client.post("/sources/switch", data=form, headers=FORM)
    assert status(database, "acme-board") is SourceStatus.PAUSED
    client.post("/sources/switch", data=form | {"to": "on"}, headers=FORM)
    assert status(database, "acme-board") is SourceStatus.ACTIVE


@pytest.mark.parametrize("source_id", ["example-alert", "odd", "gone", "unknown"])
def test_other_sources_cannot_be_switched(client: TestClient, source_id: str) -> None:
    form = {"source_id": source_id, "to": "off"}
    assert client.post("/sources/switch", data=form, headers=FORM).status_code == 400


def test_a_job_board_is_added_by_its_address(
    client: TestClient,
    database: Database,  # noqa: F811
) -> None:
    form = {"name": "Example AG", "address": "https://boards.greenhouse.io/example/jobs/1"}
    assert client.post("/sources/add", data=form, headers=FORM).status_code == 200
    assert status(database, "greenhouse-example") is SourceStatus.ACTIVE
    assert client.post("/sources/add", data=form, headers=FORM).status_code == 400
    unknown = {"name": "Other", "address": "https://careers.example.com/jobs"}
    assert client.post("/sources/add", data=unknown, headers=FORM).status_code == 400


@pytest.mark.parametrize(
    ("url", "address"),
    [
        ("https://jobs.lever.co/acme", "lever:acme"),
        ("jobs.ashbyhq.com/acme/123", "ashby:acme"),
        ("https://acme.jobs.personio.de/job/1", "personio:acme"),
        ("https://acme.recruitee.com/o/x", "recruitee:acme"),
        ("https://job-boards.greenhouse.io/acme", "greenhouse:acme"),
        ("https://jobs.lever.co/", None),
        ("https://jobs.lever.co/a%20b", None),
        ("https://example.com/acme", None),
        ("", None),
    ],
)
def test_board_addresses(url: str, address: str | None) -> None:
    assert sources.board_address(url) == address
