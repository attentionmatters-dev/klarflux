"""Shape of a batch answer that left postings without a valid answer (P8).

Logs counts only, never the answer text, so that the cause of invalid answers can
be established from the CI log: whether the model wrote text before or after the
JSON array, how long the array was, and how many output tokens it used.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping

from klarflux.ai import Completion
from klarflux.logging import log_event


def shape(completion: Completion) -> dict[str, int]:
    text = completion.text
    start = text.find("[")
    end = text.rfind("]")
    return {
        "output_tokens": completion.output_tokens,
        "text_chars": len(text),
        "chars_before_array": start if start >= 0 else len(text),
        "chars_after_array": len(text) - end - 1 if end >= 0 else 0,
        "lines": text.count("\n") + 1 if text else 0,
    }


def log_invalid_batch(step: str, completion: Completion, size: int, answered: int) -> None:
    """One line per batch with postings left without a valid answer."""
    log_event(
        f"{step.replace('-', '_')}.invalid_batch",
        size=size,
        answered=answered,
        max_tokens_hit=completion.stop_reason == "max_tokens",
        **shape(completion),
    )


def invalid_kind(completion: Completion, answers: Mapping[int, object]) -> str:
    """Why a batch has postings without a valid answer, without its content (P8)."""
    if completion.stop_reason == "max_tokens":
        return "truncated"
    match = re.search(r"\[.*\]", completion.text, re.DOTALL)
    if not match:
        return "no-list"
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return "json"
    if isinstance(items, list):
        numbers = Counter(
            item.get("id")
            for item in items
            if isinstance(item, dict) and type(item.get("id")) is int
        )
        if any(n > 1 for n in numbers.values()):
            return "duplicate"  # a number answered twice is discarded (#201)
    return "partial"
