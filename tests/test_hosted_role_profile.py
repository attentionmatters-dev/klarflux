"""The role profile of a user of the hosted application and the steps that read it."""

import pytest
from fastapi.testclient import TestClient

from klarflux.hosted import role_profile, steps
from klarflux.hosted.records import HostedStorage
from klarflux.hosted.web import AUTH_HEADER
from klarflux.role_fit import NOTICE_NO_MODEL, NOTICE_PROFILE_EMPTY
from tests.test_hosted_web import ANNA, FORM, TODAY, client, database

BEN = {AUTH_HEADER: "ben@example.com"}

__all__ = ["client", "database"]


def test_the_text_saved_last_counts_and_every_text_is_kept() -> None:
    storage = HostedStorage()
    assert role_profile.current(storage) == ""
    role_profile.save(storage, "product roles", TODAY)
    role_profile.save(storage, "  product roles  ", TODAY)
    role_profile.save(storage, "product roles, no sales", TODAY)
    assert role_profile.current(storage) == "product roles, no sales"
    assert [p.text for p in storage.role_profiles] == ["product roles", "product roles, no sales"]


def test_a_step_reads_the_profile_of_the_records_with_a_version() -> None:
    storage = HostedStorage()
    role_profile.save(storage, "product roles", TODAY)
    document = role_profile.reader(storage)("any")
    assert (document.text, document.version) == ("product roles", "saved-1")
    env = role_profile.environment({"KLARFLUX_ROLE_PROFILE_ID": "a-drive-document"})
    assert env["KLARFLUX_ROLE_PROFILE_ID"] == role_profile.DOCUMENT_ID
    assert env["KLARFLUX_MUST_HAVE_SINCE"] == role_profile.LIVE_SINCE
    named = role_profile.environment({"KLARFLUX_MUST_HAVE_SINCE": "2027-02-01"})
    assert named["KLARFLUX_MUST_HAVE_SINCE"] == "2027-02-01"


def test_the_page_saves_the_profile_for_its_user_only(client: TestClient) -> None:
    assert "Gespeichert am" not in client.get("/profile", headers=ANNA).text
    saved = client.post("/profile/role-profile", data={"text": "product roles"}, headers=FORM)
    assert saved.status_code == 200
    assert "product roles</textarea>" in client.get("/profile", headers=ANNA).text
    assert "Gespeichert am " in client.get("/profile", headers=ANNA).text
    assert "product roles</textarea>" not in client.get("/profile", headers=BEN).text


def test_a_profile_that_is_too_long_is_refused(client: TestClient) -> None:
    text = "x" * 20_001
    answer = client.post("/profile/role-profile", data={"text": text}, headers=FORM)
    assert answer.status_code == 400


def test_without_a_profile_the_step_notes_it_and_asks_no_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("KLARFLUX_ANTHROPIC_API_KEY", raising=False)
    step = steps.role_fit_step(HostedStorage(), TODAY, lambda _source, _key: None)
    assert step.notices == [NOTICE_PROFILE_EMPTY]


def test_with_a_profile_and_no_key_the_step_notes_the_missing_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("KLARFLUX_ANTHROPIC_API_KEY", raising=False)
    storage = HostedStorage()
    role_profile.save(storage, "product roles", TODAY)
    step = steps.role_fit_step(storage, TODAY, lambda _source, _key: None)
    assert step.notices == [NOTICE_NO_MODEL]
    assert steps.work_model_step(storage, TODAY, lambda _source, _key: None).errors == {}
    assert steps.must_have_step(storage, TODAY, lambda _source, _key: None).errors == {}
    assert steps.alert_text_step(storage, TODAY).errors == {}
