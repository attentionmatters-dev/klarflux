"""The scheduled run of the hosted application (ADR-0039).

Usage: ``python -m klarflux.hosted.job``, started by the platform's schedule
with the environment of ``klarflux.hosted.serve``. Runs once for every invited
user and reads what each user switched on: career sitemaps and job boards.

The steps that judge a posting read the user's role profile from the user's
records (``klarflux.hosted.steps``); a user without a role profile or a run
without a model key gets the notice of every run and no model call. Job alerts
are read as the export delivered them (``klarflux.hosted.alert_inbox``). Logs
counts only (P8).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping

from klarflux.hosted import alert_inbox, runs, serve, steps
from klarflux.logging import guarded
from klarflux.run_steps import board_step, drive_time_step, sitemap_step


def main(env: Mapping[str, str] | None = None) -> int:
    database = serve.database(os.environ if env is None else env)
    failed = runs.run_all(
        database,
        lambda user: alert_inbox.files(database, user),
        sitemaps=sitemap_step,
        boards=board_step,
        drive_times=drive_time_step,
        alert_texts=steps.alert_text_step,
        must_have=steps.must_have_step,
        role_fit=steps.role_fit_step,
        work_models=steps.work_model_step,
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(guarded(main, "hosted.job.failed"))
