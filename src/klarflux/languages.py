"""Languages named in a posting or a no-go, compared by their words (#381)."""

from __future__ import annotations

import re

GERMAN_NAMES = {"deutsch": "german", "englisch": "english", "französisch": "french"}
_WORD = re.compile(r"[^\W\d_]+")


def language_words(value: str) -> set[str]:
    """The words of a language entry in English, so that "Deutsch (C1)" is German."""
    return {GERMAN_NAMES.get(word, word) for word in _WORD.findall(value.casefold())}
