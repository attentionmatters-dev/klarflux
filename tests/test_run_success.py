"""Share of successful retrieval runs for the project page."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from typing import Any

import pytest

from tools.run_success import conclusions, render, success_ratio


def test_ratio_is_rounded_down_so_that_a_failure_stays_visible() -> None:
    assert success_ratio(["success"] * 299 + ["failure"]) == 0.99
    assert success_ratio(["success", "success"]) == 1.0


def test_cancelled_runs_do_not_count() -> None:
    assert success_ratio(["success", "cancelled", None, "timed_out"]) == 0.5


def test_no_finished_run_gives_no_series() -> None:
    assert success_ratio([]) is None
    assert render(None) == ""
    assert render(0.99).splitlines()[1] == "outcome_klarflux_run_success_ratio 0.99"


def test_reads_every_page(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = [["success"] * 100, ["failure"]]
    urls: list[str] = []

    def urlopen(request: Any, timeout: int) -> io.BytesIO:
        urls.append(request.full_url)
        runs = [{"conclusion": c} for c in pages[len(urls) - 1]]
        return io.BytesIO(json.dumps({"workflow_runs": runs}).encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    found = conclusions("o/r", "token", datetime(2026, 12, 1, tzinfo=UTC))
    assert len(found) == 101
    assert "branch=main" in urls[0] and "page=2" in urls[1]
