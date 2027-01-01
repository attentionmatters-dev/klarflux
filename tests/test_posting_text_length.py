"""How much of a posting text each model step gets. Synthetic data only (ADR-0011)."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal

from klarflux.ats_board import parse_greenhouse
from klarflux.batching import run_batches
from klarflux.models import CheckResult
from tests.fake_model import FakeModel
from tests.test_batching import CALL, PRICES, answer_every, postings
from tests.test_must_have import run_check


def test_loop_shortens_texts_unless_the_step_reads_them_whole() -> None:
    long_text = "word " * 2_000 + "end"
    model = FakeModel(reply=answer_every)
    for call, whole in ((CALL, False), (replace(CALL, max_text=40_000), True)):
        model.prompts.clear()
        run_batches(
            call,
            postings(1),
            lambda _: long_text,
            lambda: model,
            PRICES,
            Decimal("1.0"),
            10,
            lambda *_: None,
        )
        assert ("word end" in model.prompts[0]) is whole
        assert whole or len(model.prompts[0]) < 4_200


def test_a_no_go_at_the_end_of_a_long_posting_is_found() -> None:
    body = json.dumps(
        {
            "jobs": [
                {
                    "title": "Product Owner",
                    "absolute_url": "https://boards.example.com/1",
                    "content": "<p>" + "Introduction. " * 1_000 + "</p><p>Travel 80 percent</p>",
                }
            ]
        }
    ).encode()
    text = parse_greenhouse(body)[0].text

    def reply(prompt: str) -> str:
        return json.dumps([{"id": 1, "sales_core": "Travel 80 percent" in prompt}])

    outcome = run_check(postings(1), FakeModel(reply=reply), text_for=lambda p: text)
    assert [r.result for r in outcome.results] == [CheckResult.CONFLICT]
