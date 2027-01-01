"""The record of decisions the hosted application keeps for learning (behaviour 15)."""

from fastapi.testclient import TestClient

from klarflux import role_fit
from klarflux.hosted import decisions
from klarflux.hosted.database import Database
from klarflux.hosted.records import DismissReason, HostedStorage, Shown
from klarflux.models import RoleFit
from tests.factories import rule
from tests.test_hosted_web import ANNA, FORM, KEY, OTHER, THIRD, TODAY, client, database

__all__ = ["client", "database"]


def records(database: Database) -> HostedStorage:
    user = database.invited_user("anna@example.com")
    assert user is not None
    return database.load(user)[0]


def decide(client: TestClient, **form: str) -> None:
    response = client.post("/postings/decision", data=form, headers=FORM, follow_redirects=False)
    assert response.status_code == 303


def test_a_decision_is_kept_with_what_the_list_said(client: TestClient, database: Database) -> None:
    decide(client, posting_key=KEY, choice="dismiss", reason_code="place", text="too far")
    (record,) = records(database).decisions
    assert (record.choice, record.reason_code, record.reason) == (
        "dismiss",
        DismissReason.PLACE,
        "too far",
    )
    assert (record.shown, record.rank, record.listed) == (Shown.LIST, 1, 1)
    assert (record.fit, record.said) == (RoleFit.FITS, "Fits the role profile.")
    assert record.decided_on == TODAY
    assert record.prompt_version == role_fit.PROMPT_VERSION
    assert len(record.rules) == 12


def test_a_changed_decision_stands_after_the_first_one(
    client: TestClient, database: Database
) -> None:
    decide(client, posting_key=KEY, choice="dismiss", reason_code="role")
    decide(client, posting_key=KEY, choice="apply", back="/dismissed")
    first, second = decisions.history(records(database), KEY)
    assert (first.choice, first.reason_code, first.shown) == ("dismiss", "role", Shown.LIST)
    assert (second.choice, second.reason_code, second.shown) == ("apply", None, Shown.DECIDED)
    assert first.said == second.said == "Fits the role profile."


def test_a_posting_brought_back_keeps_why_it_was_sorted_out(
    client: TestClient, database: Database
) -> None:
    decide(client, posting_key=THIRD, choice="read", text="wrongly sorted out")
    (record,) = records(database).decisions
    assert (record.shown, record.said, record.exclusion) == (
        Shown.SORTED_OUT,
        "Internship",
        "no-internship",
    )
    assert record.fit is None


def test_a_posting_without_text_has_no_assessment(client: TestClient, database: Database) -> None:
    form = {"posting_key": OTHER, "posting_text": "We are looking for an owner."}
    client.post("/postings/text", data=form, headers=FORM)
    (record,) = records(database).decisions
    assert (record.choice, record.shown, record.fit, record.said) == (
        "apply",
        Shown.TITLE_ONLY,
        None,
        None,
    )


def test_a_reason_is_kept_only_for_a_dismissal(client: TestClient, database: Database) -> None:
    decide(client, posting_key=KEY, choice="apply", reason_code="place")
    assert records(database).decisions[0].reason_code is None


def test_an_unknown_reason_is_refused_and_nothing_is_kept(
    client: TestClient, database: Database
) -> None:
    form = {"posting_key": KEY, "choice": "dismiss", "reason_code": "weather"}
    assert client.post("/postings/decision", data=form, headers=FORM).status_code == 400
    assert records(database).decisions == []
    assert records(database).verdicts() == []


def test_the_rules_digest_changes_with_the_rules(database: Database) -> None:
    storage = records(database)
    before = decisions.rules_digest(storage)
    assert before == decisions.rules_digest(storage)
    user = database.invited_user("anna@example.com")
    assert user is not None
    with database.session(user) as changed:
        changed.rules.append(rule())
    assert decisions.rules_digest(records(database)) != before


def test_the_pages_show_the_reasons(client: TestClient) -> None:
    assert "Ort oder Arbeitsmodell" in client.get("/", headers=ANNA).text
    decide(client, posting_key=KEY, choice="dismiss", reason_code="employer", text="known")
    assert "Arbeitgeber, known" in client.get("/dismissed", headers=ANNA).text


def test_dismissing_and_asking_have_their_own_forms(client: TestClient) -> None:
    page = client.get("/", headers=ANNA).text
    assert "<select" not in page
    assert 'name="reason_code" value="other">Sonstiges</button>' in page
    assert "Deine Frage an den Arbeitgeber" in page
