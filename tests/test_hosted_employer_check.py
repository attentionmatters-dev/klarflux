import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from klarflux.ai import ModelError
from klarflux.hosted import employer_check
from klarflux.hosted.database import Database
from klarflux.hosted.employer_check import WebResearcher, parse_answer
from klarflux.hosted.records import EmployerCheck, Reputation
from klarflux.hosted.web import Config, create_app
from tests.test_hosted_web import ANNA, FORM, KEY, TODAY, database  # noqa: F401

EMPLOYER = "Example Analytics GmbH"


def check(on: date = TODAY, employer: str = EMPLOYER) -> EmployerCheck:
    return EmployerCheck(
        employer=employer,
        checked_on=on,
        reputation=Reputation.CRITICAL_VOICES,
        summary="Auf einer Plattform 3,4 von 5 bei 120 Bewertungen.",
        links=("https://reviews.example.com/example-analytics",),
    )


@dataclass
class FakeResearcher:
    fails: bool = False
    asked: list[str] = field(default_factory=list)

    def check(self, employer: str, location: str | None, today: date) -> EmployerCheck:
        self.asked.append(employer)
        if self.fails:
            raise ModelError("no answer")
        return check(today, employer)


def app(database: Database, researcher: FakeResearcher | None) -> TestClient:  # noqa: F811
    return TestClient(create_app(Config(database, today=lambda: TODAY, researcher=researcher)))


def test_without_a_researcher_no_check_is_offered(database: Database) -> None:  # noqa: F811
    client = app(database, None)
    assert "Arbeitgeber prüfen" not in client.get("/", headers=ANNA).text
    response = client.post("/employers/check", data={"posting_key": KEY}, headers=FORM)
    assert response.status_code == 400


def test_a_check_is_shown_and_reused(database: Database) -> None:  # noqa: F811
    researcher = FakeResearcher()
    client = app(database, researcher)
    assert "Arbeitgeber prüfen" in client.get("/", headers=ANNA).text
    client.post("/employers/check", data={"posting_key": KEY}, headers=FORM)
    client.post("/employers/check", data={"posting_key": KEY}, headers=FORM)
    assert researcher.asked == [EMPLOYER]
    page = client.get("/", headers=ANNA).text
    assert "Kritische Stimmen vorhanden" in page
    assert "120 Bewertungen" in page
    assert "https://reviews.example.com/example-analytics" in page


def test_an_old_check_can_be_renewed(database: Database) -> None:  # noqa: F811
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    with database.session(anna) as storage:
        storage.append_employer_checks([check(TODAY - timedelta(days=91))])
    researcher = FakeResearcher()
    client = app(database, researcher)
    assert "Arbeitgeber prüfen" in client.get("/", headers=ANNA).text
    client.post("/employers/check", data={"posting_key": KEY}, headers=FORM)
    assert researcher.asked == [EMPLOYER]


def test_the_daily_limit_and_a_failed_check_give_a_notice(database: Database) -> None:  # noqa: F811
    failing = app(database, FakeResearcher(fails=True))
    failed = failing.post("/employers/check", data={"posting_key": KEY}, headers=FORM)
    assert failed.status_code == 502
    anna = database.invited_user("anna@example.com")
    assert anna is not None
    with database.session(anna) as storage:
        storage.append_employer_checks(
            [check(employer=f"Other {n} GmbH") for n in range(employer_check.DAILY_LIMIT)]
        )
    researcher = FakeResearcher()
    limited = app(database, researcher).post(
        "/employers/check", data={"posting_key": KEY}, headers=FORM
    )
    assert limited.status_code == 429
    assert researcher.asked == []


def test_an_unknown_posting_is_refused(database: Database) -> None:  # noqa: F811
    client = app(database, FakeResearcher())
    response = client.post("/employers/check", data={"posting_key": "nope"}, headers=FORM)
    assert response.status_code == 400


def test_the_answer_is_parsed_strictly() -> None:
    text = (
        'Here: {"reputation": "unknown", "summary": "Kaum Daten.", '
        '"links": ["https://a.example.com/x", "http://b.example.com", 3]}'
    )
    parsed = parse_answer(text, EMPLOYER, TODAY)
    assert parsed.reputation is Reputation.UNKNOWN
    assert parsed.links == ("https://a.example.com/x",)
    for broken in ("no json", '{"reputation": "great", "summary": "x"}', '{"summary": "x"}', "[]"):
        with pytest.raises(ModelError):
            parse_answer(broken, EMPLOYER, TODAY)


class FakeResponse:
    def __init__(self, status: int, body: Any) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> Any:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeRequests:
    def __init__(self, *responses: FakeResponse) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if not self.responses:
            raise OSError("no network")
        return self.responses.pop(0)


ANSWER = {"type": "text", "text": '{"reputation": "unremarkable", "summary": "Ruhig."}'}


def test_the_researcher_searches_the_web_and_resumes_a_paused_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paused = {
        "stop_reason": "pause_turn",
        "content": [{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {}}],
        "container": {"id": "c1"},
    }
    fake = FakeRequests(
        FakeResponse(200, paused),
        FakeResponse(200, {"stop_reason": "end_turn", "content": [ANSWER]}),
    )
    monkeypatch.setitem(sys.modules, "requests", fake)
    found = WebResearcher("key").check(EMPLOYER, "Berlin", TODAY)
    assert found.reputation is Reputation.UNREMARKABLE
    first, second = (call["json"] for call in fake.calls)
    assert first["tools"][0]["type"] == "web_search_20260318"
    assert "Berlin" in first["messages"][0]["content"]
    assert fake.calls[0]["headers"]["x-api-key"] == "key"
    assert second["messages"][1] == {"role": "assistant", "content": paused["content"]}
    assert second["container"] == "c1"


@pytest.mark.parametrize(
    "responses",
    [
        [],
        [FakeResponse(529, {})],
        [FakeResponse(200, ValueError("no json"))],
        [FakeResponse(200, [])],
        [FakeResponse(200, {"stop_reason": "refusal", "content": []})],
    ],
)
def test_a_failed_call_is_a_model_error(
    monkeypatch: pytest.MonkeyPatch, responses: list[FakeResponse]
) -> None:
    monkeypatch.setitem(sys.modules, "requests", FakeRequests(*responses))
    with pytest.raises(ModelError):
        WebResearcher("key").check(EMPLOYER, None, TODAY)


def test_the_researcher_is_configured_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("KLARFLUX_ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ModelError):
        WebResearcher.from_env()
    monkeypatch.setenv("KLARFLUX_ANTHROPIC_API_KEY", "key")
    monkeypatch.setenv("KLARFLUX_EMPLOYER_CHECK_MODEL", "some-model")
    assert WebResearcher.from_env() == WebResearcher("key", "some-model")
