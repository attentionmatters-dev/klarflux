"""Entries of an inbox the candidate only adds lines to: which are new, which counts (#383).

A verdict, an application status or a role name is stored once. If the candidate
changes it and changes it back on the same day, the last line equals the first;
without storing it once more, the entry in between would count.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from datetime import date

from klarflux.models import ApplicationEvent, PostingVerdict, RoleName


@dataclass(frozen=True)
class Kind[R]:
    """How entries of one kind are compared: what they are about, and from which day."""

    label: str
    key: Callable[[R], str]
    day: Callable[[R], date]
    identity: Callable[[R], Hashable]
    by_day: bool = True
    """Whether an entry with an earlier day never replaces a later one."""

    def counting(self, records: Sequence[R]) -> dict[str, R]:
        """The entry that counts per key; later entries win ties."""
        latest: dict[str, R] = {}
        for record in records:
            current = latest.get(self.key(record))
            if current is None or not self.by_day or self.day(record) >= self.day(current):
                latest[self.key(record)] = record
        return latest

    def new(self, records: Sequence[R], stored: Sequence[R]) -> list[R]:
        """Entries not stored yet, and once more one the candidate returned to on the same day.

        It is added only if the entry that counts so far is itself in the inbox, so
        a second reading changes nothing.
        """
        seen = {self.identity(r) for r in stored}
        new: list[R] = []
        for record in records:
            if self.identity(record) not in seen:
                seen.add(self.identity(record))
                new.append(record)
        counting = self.counting([*stored, *new])
        known = {self.identity(r) for r in records}
        for key, last in self.counting(records).items():
            current = counting[key]
            returned = self.identity(last) != self.identity(current)
            if returned and self.day(last) == self.day(current) and self.identity(current) in known:
                new.append(last)
        return new

    def repeated(self, stored: Sequence[R], new: Sequence[R]) -> bool:
        """Whether a write would store an entry again that counts already."""
        seen = {self.identity(r) for r in stored}
        counting = self.counting(stored)
        for record in new:
            current = counting.get(self.key(record))
            if self.identity(record) in seen and (
                current is None
                or self.identity(current) == self.identity(record)
                or self.day(current) != self.day(record)
            ):
                return True
            seen.add(self.identity(record))
            if current is None or not self.by_day or self.day(record) >= self.day(current):
                counting[self.key(record)] = record
        return False


VERDICTS = Kind[PostingVerdict](
    "verdict", lambda v: v.posting_key, lambda v: v.given_on, lambda v: v.identity()
)
EVENTS = Kind[ApplicationEvent](
    "application event", lambda e: e.posting_key, lambda e: e.given_on, lambda e: e.identity()
)
ROLE_NAMES = Kind[RoleName](
    "role name entry", lambda r: r.key(), lambda r: r.added_on, lambda r: r.identity(), by_day=False
)
