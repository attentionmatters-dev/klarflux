from pathlib import Path

import pytest

from klarflux.hosted import job, runs, serve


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
