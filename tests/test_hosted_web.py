from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from klarflux.hosted.database import Database
from klarflux.hosted.web import AUTH_HEADER, Config, create_app
from klarflux.models import ShortlistItem, SortedOutItem, TriageItem, Verdict
from tests.factories import DAY, posting, run

TODAY = date(2026, 12, 30)
ANNA = {AUTH_HEADER: "anna@example.com"}
FORM = {"origin": "http://testserver", **ANNA}
KEY = "https://jobs.example.com/acme/123"
OTHER = "https://jobs.example.com/acme/456"
THIRD = "https://jobs.example.com/acme/789"


def shortlisted(**overrides: object) -> ShortlistItem:
    values = {
        "rank": 1,
        "fit": "fits",
        "title": "Product Manager",
        "employer": "Example Analytics GmbH",
        "reason": "Fits the role profile.",
        "url": KEY,
        "found_on": DAY,
        "posting_key": KEY,
    }
    return ShortlistItem.model_validate(values | overrides)


@pytest.fixture
def database() -> Database:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    db = Database(engine)
    db.create_tables()
    with db.session(db.invite("anna@example.com")) as storage:
        storage.append_postings(
            [
                posting(),
                posting(posting_key=OTHER, url=OTHER, title="Owner"),
                posting(posting_key=THIRD, url=THIRD, title="Intern", employer="Example AG"),
            ]
        )
        storage.shortlist = [shortlisted()]
        storage.title_triage = [
            TriageItem(
                title="Owner",
                employer="Example Analytics GmbH",
                url=OTHER,
                found_on=DAY,
                posting_key=OTHER,
            )
        ]
        storage.sorted_out = [
            SortedOutItem(
                title="Intern",
                employer="Example AG",
                reason="Internship",
                url=KEY,
                found_on=DAY,
                posting_key=THIRD,
                exclusion="no-internship",
            )
        ]
        storage.append_run(run())
    db.invite("ben@example.com")
    return db


@pytest.fixture
def client(database: Database) -> TestClient:
    return TestClient(create_app(Config(database, today=lambda: TODAY, version="abc")))


def test_pages_limit_what_a_browser_may_load(client: TestClient) -> None:
    policy = client.get("/", headers=ANNA).headers["content-security-policy"]
    for directive in ("default-src 'self'", "base-uri 'none'", "form-action 'self'"):
        assert directive in policy


def test_health_and_version_need_no_sign_in(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/version").json() == {"version": "abc"}


@pytest.mark.parametrize("headers", [{}, {AUTH_HEADER: "stranger@example.com"}])
def test_without_an_invitation_there_is_a_notice_and_no_data(
    client: TestClient, headers: dict[str, str]
) -> None:
    for path in ("/", "/applications", "/sorted-out", "/runs"):
        response = client.get(path, headers=headers)
        assert response.status_code == 403
        assert "Kein Zugang" in response.text
        assert "Product Manager" not in response.text


def test_the_list_shows_open_postings_with_and_without_text(client: TestClient) -> None:
    page = client.get("/", headers=ANNA).text
    assert "2 offene Stellen" in page
    assert "Fits the role profile." in page
    assert "Nur Titel" in page
    assert page.index("Product Manager") < page.index("Owner")
    assert "default-src 'self'" in client.get("/", headers=ANNA).headers["content-security-policy"]


def test_another_user_sees_none_of_it(client: TestClient) -> None:
    page = client.get("/", headers={AUTH_HEADER: "ben@example.com"}).text
    assert "0 offene Stellen" in page
    assert "Product Manager" not in page


def test_applying_moves_a_posting_to_the_applications(
    client: TestClient, database: Database
) -> None:
    form = {"posting_key": KEY, "choice": "apply", "text": ""}
    response = client.post("/postings/decision", data=form, headers=FORM, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/", headers=ANNA).text
    assert "1 offene Stellen" in page
    assert "Bewerbung bei dieser Firma läuft" in page
    assert "Zum Bewerben vorgemerkt" in client.get("/applications", headers=ANNA).text
    user = database.invited_user("anna@example.com")
    assert user is not None
    assert database.load(user)[0].verdicts()[0].given_on == TODAY


def test_dismissing_records_the_reason(client: TestClient, database: Database) -> None:
    form = {"posting_key": KEY, "choice": "dismiss", "text": " too much travel "}
    client.post("/postings/decision", data=form, headers=FORM)
    user = database.invited_user("anna@example.com")
    assert user is not None
    verdict = database.load(user)[0].verdicts()[0]
    assert (verdict.verdict, verdict.reason) == (Verdict.DISMISS, "too much travel")
    assert "Product Manager" not in client.get("/applications", headers=ANNA).text


def test_a_question_keeps_the_posting(client: TestClient) -> None:
    form = {"posting_key": OTHER, "choice": "ask", "text": "How much travel?"}
    client.post("/postings/decision", data=form, headers=FORM)
    page = client.get("/applications", headers=ANNA).text
    assert "Frage notiert" in page
    assert "How much travel?" in page


def test_an_event_changes_the_state_of_an_application(client: TestClient) -> None:
    client.post("/postings/decision", data={"posting_key": KEY, "choice": "apply"}, headers=FORM)
    form = {"posting_key": KEY, "status": "applied", "note": "by e-mail"}
    response = client.post("/applications/event", data=form, headers=FORM, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/applications", headers=ANNA).text
    assert "Beworben" in page
    assert "by e-mail" in page


@pytest.mark.parametrize(
    ("path", "form"),
    [
        ("/postings/decision", {"posting_key": "unknown", "choice": "apply"}),
        ("/postings/decision", {"posting_key": KEY, "choice": "something"}),
        ("/applications/event", {"posting_key": KEY, "status": "applied"}),
        ("/applications/event", {"posting_key": OTHER, "status": "nonsense"}),
    ],
)
def test_invalid_input_is_refused(client: TestClient, path: str, form: dict[str, str]) -> None:
    response = client.post(path, data=form, headers=FORM)
    assert response.status_code == 400
    assert "nicht geklappt" in response.text


def test_a_form_from_another_site_is_refused(client: TestClient, database: Database) -> None:
    form = {"posting_key": KEY, "choice": "dismiss"}
    for headers in (ANNA, {**ANNA, "origin": "https://elsewhere.example"}):
        assert client.post("/postings/decision", data=form, headers=headers).status_code == 403
    user = database.invited_user("anna@example.com")
    assert user is not None
    assert database.load(user)[0].verdicts() == []


def test_a_user_cannot_decide_on_another_users_posting(client: TestClient) -> None:
    headers = {"origin": "http://testserver", AUTH_HEADER: "ben@example.com"}
    form = {"posting_key": KEY, "choice": "apply"}
    assert client.post("/postings/decision", data=form, headers=headers).status_code == 400
    assert "2 offene Stellen" in client.get("/", headers=ANNA).text


def test_sorted_out_and_runs_are_listed(client: TestClient) -> None:
    assert "Internship" in client.get("/sorted-out", headers=ANNA).text
    assert "Vollständig" in client.get("/runs", headers=ANNA).text
    assert "Alert-Texte gefunden" in client.get("/runs", headers=ANNA).text
    assert "Wegen Ort aussortiert" in client.get("/runs", headers=ANNA).text
    assert "Stand aller Stellen nach dem Lauf" in client.get("/runs", headers=ANNA).text
    assert "Fahrzeiten: noch kein Ort" in client.get("/runs", headers=ANNA).text


def test_a_local_run_works_without_the_sign_in_header(database: Database) -> None:
    local = TestClient(create_app(Config(database, dev_user="anna@example.com")))
    assert "2 offene Stellen" in local.get("/").text


def test_a_dismissal_can_be_changed(client: TestClient) -> None:
    client.post("/postings/decision", data={"posting_key": KEY, "choice": "dismiss"}, headers=FORM)
    assert "Product Manager" in client.get("/dismissed", headers=ANNA).text
    form = {"posting_key": KEY, "choice": "apply", "back": "/dismissed"}
    response = client.post("/postings/decision", data=form, headers=FORM, follow_redirects=False)
    assert response.headers["location"] == "/dismissed"
    assert "Product Manager" not in client.get("/dismissed", headers=ANNA).text
    assert "Zum Bewerben vorgemerkt" in client.get("/applications", headers=ANNA).text


def test_a_kept_posting_can_be_dismissed_after_all(client: TestClient) -> None:
    client.post("/postings/decision", data={"posting_key": KEY, "choice": "apply"}, headers=FORM)
    form = {"posting_key": KEY, "choice": "dismiss", "back": "https://elsewhere.example"}
    response = client.post("/postings/decision", data=form, headers=FORM, follow_redirects=False)
    assert response.headers["location"] == "/"
    assert "Product Manager" not in client.get("/applications", headers=ANNA).text
    assert "Product Manager" in client.get("/dismissed", headers=ANNA).text


def test_a_wrongly_sorted_out_posting_can_be_brought_back(client: TestClient) -> None:
    form = {"posting_key": THIRD, "choice": "read", "text": "wrongly sorted out"}
    client.post("/postings/decision", data=form, headers=FORM)
    assert "Internship" not in client.get("/sorted-out", headers=ANNA).text
    page = client.get("/applications", headers=ANNA).text
    assert "Erst lesen" in page
    assert "wrongly sorted out" in page


def test_the_demo_shows_invented_postings_only() -> None:
    from klarflux.hosted.demo import demo_app

    demo = TestClient(demo_app())
    assert "4 offene Stellen" in demo.get("/").text
    assert "Aussortiert" in demo.get("/sorted-out").text
    assert "Vollständig" in demo.get("/runs").text
    assert "Himalayas" in demo.get("/sources").text
    page = demo.get("/").text
    key = page.split('action="/employers/check"', 1)[1].split('value="', 1)[1].split('"', 1)[0]
    form = {"posting_key": key}
    demo.post("/employers/check", data=form, headers={"origin": "http://testserver"})
    assert "Erfundenes Beispiel" in demo.get("/").text


def test_a_posting_with_title_only_asks_for_its_text(client: TestClient) -> None:
    assert "/postings/text?posting_key=" in client.get("/", headers=ANNA).text
    page = client.get("/postings/text", params={"posting_key": OTHER}, headers=ANNA)
    assert page.status_code == 200
    assert "Owner" in page.text


def test_the_pasted_text_is_kept_and_the_posting_is_applied_for(
    client: TestClient, database: Database
) -> None:
    form = {"posting_key": OTHER, "posting_text": "  We are looking for an owner.  "}
    response = client.post("/postings/text", data=form, headers=FORM, follow_redirects=False)
    assert response.headers["location"] == "/applications"
    assert "Owner" in client.get("/applications", headers=ANNA).text
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    pasted = database.load(anna)[0].pasted_text(OTHER)
    assert pasted is not None
    assert pasted.text == "We are looking for an owner."


def test_an_empty_text_or_an_unknown_posting_is_refused(client: TestClient) -> None:
    empty = client.post(
        "/postings/text", data={"posting_key": OTHER, "posting_text": "   "}, headers=FORM
    )
    assert empty.status_code == 400
    unknown = {"posting_key": "https://jobs.example.com/none", "posting_text": "text"}
    assert client.post("/postings/text", data=unknown, headers=FORM).status_code == 400
    missing = client.get("/postings/text", params={"posting_key": "nope"}, headers=ANNA)
    assert missing.status_code == 404
