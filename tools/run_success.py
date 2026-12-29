"""Share of successful retrieval runs of the last 30 days (docs/product/outcome-kpis.md).

Reads the finished runs of the workflow *Retrieve postings* on ``main`` from the
GitHub API. A run counts as successful when its workflow ended without an error;
runs cancelled by hand are left out. Prints one series in the Prometheus text
format, in whole percent rounded down, so that one failed run is never shown as
100 %; prints nothing without a finished run.

Usage: ``GH_TOKEN=... python3 tools/run_success.py <owner/repository>``
"""

from __future__ import annotations

import json
import math
import os
import sys
import urllib.parse
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

WINDOW = timedelta(days=30)
NAME = "outcome_klarflux_run_success_ratio"
FAILED = frozenset({"failure", "timed_out", "startup_failure"})
PAGE = 100


def success_ratio(conclusions: Sequence[str | None]) -> float | None:
    good = sum(c == "success" for c in conclusions)
    finished = good + sum(c in FAILED for c in conclusions)
    return math.floor(100 * good / finished) / 100 if finished else None


def render(ratio: float | None) -> str:
    return "" if ratio is None else f"# TYPE {NAME} gauge\n{NAME} {ratio:.2f}\n"


def conclusions(repository: str, token: str, since: datetime) -> list[str | None]:
    """Conclusions of the finished runs since ``since``."""
    found: list[str | None] = []
    for page in range(1, 11):
        query = urllib.parse.urlencode(
            {
                "branch": "main",
                "status": "completed",
                "created": f">={since:%Y-%m-%dT%H:%M:%SZ}",
                "per_page": PAGE,
                "page": page,
            }
        )
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repository}/actions/workflows/"
            f"retrieve-postings.yml/runs?{query}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            runs = json.load(response)["workflow_runs"]
        found += [run["conclusion"] for run in runs]
        if len(runs) < PAGE:
            break
    return found


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write((__doc__ or "") + "\n")
        return 2
    since = datetime.now(UTC) - WINDOW
    runs = conclusions(sys.argv[1], os.environ["GH_TOKEN"], since)
    sys.stdout.write(render(success_ratio(runs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
