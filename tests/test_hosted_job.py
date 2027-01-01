from datetime import date
from pathlib import Path

import pytest

from klarflux.hosted import alert_inbox, job, runs, serve
from tests import synthetic


def env(tmp_path: Path) -> dict[str, str]:
    return {
        "KLARFLUX_DATABASE_URL": f"sqlite:///{tmp_path}/app.db",
        "KLARFLUX_INVITED": "anna@example.com,ben@example.com",
    }


def test_the_job_runs_once_for_every_invited_user(tmp_path: Path) -> None:
    assert job.main(env(tmp_path)) == 0
    database = serve.database(env(tmp_path))
    for user in database.invited_users():
        (run,) = database.load(user)[0].runs
        assert run.postings_found == 0


def test_a_failed_run_gives_a_failing_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs, "run_all", lambda *_args, **_steps: 1)
    assert job.main(env(tmp_path)) == 1


def test_the_run_reads_the_alerts_delivered_to_a_user(tmp_path: Path) -> None:
    database = serve.database(env(tmp_path))
    anna, ben = database.invited_users()
    for raw in synthetic.alert_files():
        alert_inbox.accept(database, anna, raw, date.today())
    assert job.main(env(tmp_path)) == 0
    assert database.load(anna)[0].runs[-1].postings_found > 0
    assert database.load(ben)[0].runs[-1].postings_found == 0


def test_the_job_looks_up_alert_texts_and_drive_times(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def run_all(*_args: object, **steps: object) -> int:
        asked.extend(steps)
        return 0

    monkeypatch.setattr(runs, "run_all", run_all)
    assert job.main(env(tmp_path)) == 0
    assert "alert_texts" in asked
    assert "drive_times" in asked
