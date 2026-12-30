"""Runs after a disturbance and checks that notice it (#383). Synthetic data only (ADR-0011)."""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from klarflux.budget import BUDGET, MAX_FAILED_CALLS, answer_limit
from klarflux.drive_times import NOTICE_WAITING, look_up
from klarflux.fetching import DEADLINE, FetchError, TimeLimitReached
from klarflux.google_drive import Document
from klarflux.models import Decision, Source, SourceType
from klarflux.must_have_step import run_step as check_must_haves
from klarflux.recall_probe import NOTICE_FAILED
from klarflux.recall_probe import run_step as take_over_probe
from klarflux.role_fit import run_step as judge_fit
from klarflux.role_names import run_step as take_over_names
from klarflux.route_service import service_from_env
from klarflux.source_inbox import parse_inbox
from klarflux.source_inbox import run_step as take_over_sources
from klarflux.storage import InMemoryStorage, StorageError
from klarflux.verdicts import run_step as take_over_verdicts
from klarflux.work_model import run_step as assess_work_model
from tests import test_alert_texts as alerts
from tests import test_drive_times as drive
from tests import test_must_have as must
from tests import test_recall_probe as recall
from tests import test_role_fit as fits
from tests import test_role_names as names
from tests import test_source_inbox as inbox
from tests import test_verdicts as verdicts
from tests import test_work_model as work
from tests.factories import posting, source
from tests.fake_model import FakeModel
from tests.test_batching import loop_over

# Time limit and outages


def test_a_text_not_read_because_of_the_time_limit_is_due_again() -> None:
    store = must.store_with(must.postings(1, found_on=must.TODAY))
    DEADLINE.start(0)
    first = check_must_haves(
        store, must.TODAY, must.ENV, lambda: FakeModel(reply=must.reply_with()), lambda s, u: None
    )
    assert (first.checked, store.checks) == (0, [])
    DEADLINE.stop()
    assert must.step(store, FakeModel(reply=must.reply_with())).checked == 1


def test_the_model_is_not_called_again_after_failures_in_a_row() -> None:
    model = FakeModel(fail=True, fail_status=529)
    loop, _ = loop_over(must.postings(100), model)
    assert loop.failed_calls == MAX_FAILED_CALLS
    loop, _ = loop_over(must.postings(100), model)
    assert loop.failed_calls == 0
    BUDGET.start(Decimal(1))
    assert loop_over(must.postings(100), model)[0].failed_calls == MAX_FAILED_CALLS


def test_a_failing_map_service_is_left_alone() -> None:
    service = drive.FakeService({})
    service.fail = FetchError("request failed", 500)
    step, _ = look_up(service, drive.nearby(), list("ABCDEF"), drive.DAY, 10)
    assert step.errors == {"drive-time-failed-500": 3}
    service.fail = TimeLimitReached()
    step, _ = look_up(service, drive.nearby(), list("ABCDEF"), drive.DAY, 10)
    assert (step.errors, step.notices) == ({}, [NOTICE_WAITING])


def test_the_map_service_shares_the_time_limit_of_the_run() -> None:
    service = service_from_env({"KLARFLUX_ORS_API_KEY": "synthetic"})
    assert service is not None
    DEADLINE.start(0)
    with pytest.raises(TimeLimitReached):
        service.locate("Nahstadt")


def test_the_work_model_waits_for_a_text_that_could_not_be_read() -> None:
    texts = source(source_id="example-careers", type=SourceType.CAREER_SITEMAP, name="Example")
    item = work.item(1).model_copy(update={"source_id": "example-careers"})
    store = InMemoryStorage(
        sources=[texts], postings=[item], stored_verdicts=[work.verdict(1, Decision.APPLY)]
    )

    def assess(days: int) -> int:
        model = FakeModel(reply=lambda _: '[{"id": 1, "level": "unknown", "reason": "None."}]')
        day = work.TODAY + timedelta(days=days)
        document = Document(text=work.PROFILE, version="v1")
        return assess_work_model(
            store, day, work.ENV, lambda _: document, lambda: model, lambda s, u: None
        ).assessed

    assert [assess(0), assess(3)] == [0, 1]


def test_a_failed_role_fit_of_a_found_text_is_repeated() -> None:
    storage = alerts.store(alerts.alert_posting())
    fetcher = alerts.FakeFetcher(alerts.board("exampleanalytics", "Product Manager"))
    alerts.step(storage, fetcher, model=FakeModel(fail=True))
    assert storage.checks == []
    before = len(storage.role_fits)
    alerts.step(storage, fetcher)
    assert (len(storage.role_fits), len(storage.checks)) == (before + 1, 1)


# Output limits


def test_every_ai_step_leaves_room_for_thinking() -> None:
    from klarflux import must_have, role_fit, role_names, title_shadow, work_model

    for step in (must_have, role_fit, role_names, title_shadow, work_model):
        assert answer_limit(step.BATCH_SIZE, 100) <= step.MAX_TOKENS


# Inbox records


def test_a_status_the_candidate_returns_to_on_the_same_day_counts() -> None:
    storage = verdicts.store()
    lines = [
        json.dumps({"posting_key": verdicts.KEY_A, "given_on": "2026-11-27", "status": status})
        for status in ("question_sent", "applied", "question_sent")
    ]
    for expected in (3, 0):
        step = take_over_verdicts(
            storage, verdicts.TODAY, verdicts.ENV, lambda _: verdicts.inbox(*lines)
        )
        assert step.events_taken_over == expected
    assert storage.application_events()[-1].status == "question_sent"
    with pytest.raises(StorageError):
        storage.append_application_events(storage.application_events()[-1:])


def test_a_role_name_approved_again_on_the_same_day_counts() -> None:
    storage = InMemoryStorage()
    lines = "\n".join(
        names.line(name="Solutions Engineer", status=status)
        for status in ("approved", "rejected", "approved")
    )
    for expected in (3, 0):
        step = take_over_names(
            storage, names.TODAY, names.env(), names.reader(lines), lambda: FakeModel()
        )
        assert step.taken_over == expected
    assert storage.role_names()[-1].status == "approved"


def test_a_typo_in_the_register_does_not_add_the_source_again() -> None:
    from klarflux.sheets import SheetsStorage
    from tests.fake_sheets import FakeSheetsApi

    api = FakeSheetsApi()
    storage = SheetsStorage(api)
    storage.ensure_structure()
    parsed = parse_inbox(inbox.line(), inbox.TODAY).sources
    storage.append_sources(parsed)
    rows = api.data["sources"]
    rows[1][rows[0].index("status")] = "Paused"
    step = take_over_sources(storage, inbox.TODAY, inbox.ENV, lambda _: inbox.inbox(inbox.line()))
    assert step.taken_over == 0


# Measures and checks


def test_recall_measures_that_could_not_be_written_follow() -> None:
    storage = recall.store()

    class Broken(InMemoryStorage):
        def append_evaluations(self, rows: Any) -> None:
            raise StorageError("synthetic")

    storage.__class__ = Broken
    assert take_over_probe(
        storage, recall.TODAY, recall.ENV, recall.inbox(recall.line())
    ).notices == [NOTICE_FAILED]
    storage.__class__ = InMemoryStorage
    step = take_over_probe(storage, recall.TODAY, recall.ENV, recall.inbox(recall.line()))
    assert step.taken_over == 0
    assert step.evaluation_rows > 0


def test_old_alert_postings_do_not_silence_the_role_fit_health_check() -> None:
    def left(days: int) -> int:
        store = InMemoryStorage(
            sources=[fits.SITEMAP_SOURCE],
            postings=[posting(found_on=fits.TODAY - timedelta(days=days))],
        )

        def reader(_: Source, url: str) -> str | None:
            return None

        return judge_fit(
            store, fits.TODAY, fits.ENV, lambda _: fits.document(), lambda: FakeModel(), reader
        ).without_text

    assert [left(0), left(5)] == [1, 0]


def test_a_cv_line_with_an_unknown_inventory_id_fails() -> None:
    from tests.test_cv_selection import GOOD_LINE, selection_checks

    invented = GOOD_LINE.model_copy(update={"ids": ("MU-02", "XX-99")})
    passed, detail = selection_checks(invented)["cv-line-source"]
    assert not passed
    assert "XX-99" in detail
