"""Records only the hosted application keeps, next to the records of the run.

The run reads posting texts from the sources and keeps none. A posting found
with its title only has no text to read, so the user pastes it in before
applying (spec *Hosted app*, behaviour 9).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Annotated

from pydantic import StringConstraints

from klarflux.models import Record, Text
from klarflux.storage import InMemoryStorage

MAX_POSTING_TEXT = 40_000

PostingText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_POSTING_TEXT)
]


class PastedText(Record):
    """The text of a posting as the user pasted it in."""

    posting_key: Text
    text: PostingText
    pasted_on: date


@dataclass
class HostedStorage(InMemoryStorage):
    """The storage of one user of the hosted application."""

    pasted_texts: list[PastedText] = field(default_factory=list)

    def pasted_text(self, posting_key: str) -> PastedText | None:
        """The text pasted last for a posting."""
        found = [t for t in self.pasted_texts if t.posting_key == posting_key]
        return found[-1] if found else None

    def append_pasted_texts(self, texts: list[PastedText]) -> None:
        self.pasted_texts.extend(texts)
