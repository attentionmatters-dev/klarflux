"""The scheduled run of the hosted application (ADR-0039).

Usage: ``python -m klarflux.hosted.job``, started by the platform's schedule
with the environment of ``klarflux.hosted.serve``. Runs once for every invited
user and reads what each user switched on: career sitemaps and job boards.

The steps that judge a posting against the user's profile are not part of this
run yet: they read the profile from the owner's documents, and the hosted
profile is a later increment of the spec. Job alerts reach the run the same way
once the application receives them. Logs counts only (P8).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping

from klarflux.hosted import runs, serve
from klarflux.logging import guarded
from klarflux.run_steps import board_step, sitemap_step


def main(env: Mapping[str, str] | None = None) -> int:
    database = serve.database(os.environ if env is None else env)
    failed = runs.run_all(database, lambda _user: (), sitemaps=sitemap_step, boards=board_step)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(guarded(main, "hosted.job.failed"))
