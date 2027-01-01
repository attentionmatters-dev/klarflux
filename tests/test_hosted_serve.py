from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from klarflux.hosted import serve
from klarflux.hosted.web import AUTH_HEADER, create_app


def env(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {"KLARFLUX_DATABASE_URL": f"sqlite:///{tmp_path}/app.db", **extra}


def test_the_application_starts_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KLARFLUX_ANTHROPIC_API_KEY", raising=False)
    settings = env(tmp_path, KLARFLUX_INVITED=" Erika@example.com ,", APP_COMMIT="abc123")
    config = serve.config(settings)
    client = TestClient(create_app(config))
    assert client.get("/version").json() == {"version": "abc123"}
    assert client.get("/", headers={AUTH_HEADER: "erika@example.com"}).status_code == 200
    assert client.get("/", headers={AUTH_HEADER: "other@example.com"}).status_code == 403
    assert client.get("/").status_code == 403
    assert config.researcher is None


def test_the_list_of_invited_users_is_applied_at_every_start(tmp_path: Path) -> None:
    first = serve.database(env(tmp_path, KLARFLUX_INVITED="a@example.com,b@example.com"))
    a = first.invited_user("a@example.com")
    with first.session(a or 0) as storage:
        storage.rules.clear()
    second = serve.database(env(tmp_path, KLARFLUX_INVITED="b@example.com,c@example.com"))
    assert second.invited_user("a@example.com") is None
    assert second.invited_user("b@example.com") is not None
    assert second.invited_user("c@example.com") is not None
    again = serve.database(env(tmp_path, KLARFLUX_INVITED="a@example.com"))
    assert again.invited_user("a@example.com") == a


def test_an_employer_check_needs_a_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KLARFLUX_ANTHROPIC_API_KEY", "test-key")
    config = serve.config(env(tmp_path))
    assert config.researcher is not None and config.splitter is not None


def test_without_a_key_there_is_neither_employer_check_nor_cv_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KLARFLUX_ANTHROPIC_API_KEY", raising=False)
    config = serve.config(env(tmp_path))
    assert config.researcher is None and config.splitter is None


def test_without_a_database_the_application_does_not_start(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError):
        serve.config({})
    monkeypatch.setenv("KLARFLUX_DATABASE_URL", "sqlite://")
    assert serve.app().title
