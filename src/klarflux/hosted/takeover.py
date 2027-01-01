"""Taking over the records of the sheet-based Klarflux into the hosted application.

The user downloads the Klarflux sheet as a spreadsheet file and uploads it.
The file is read by the sheet contract (`docs/architecture/sheet-contract.md`),
the same way the run reads the sheet. The application then holds a copy; the
sheet itself is never touched and needs no access from the server (ADR-0038).

Taking over can be repeated. Lists the run only appends to gain the rows the
application does not hold yet; lists the run rewrites are replaced by the
state of the sheet. What the user did in the application stays.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from typing import Any

from openpyxl import load_workbook
from pydantic import BaseModel, ValidationError

from klarflux.hosted.records import HostedStorage
from klarflux.sheets import TABS, from_row

MAX_FILE_BYTES = 20_000_000
MAX_UNPACKED_BYTES = 200_000_000
MAX_ROWS = 100_000

LISTS: dict[str, str] = {
    "sources": "sources",
    "rules": "rules",
    "postings": "postings",
    "review_queue": "review_queue",
    "runs": "runs",
    "role_fit": "role_fits",
    "verdicts": "stored_verdicts",
    "shortlist": "shortlist",
    "in_progress": "in_progress",
    "sorted_out": "sorted_out",
    "title_triage": "title_triage",
    "work_model": "work_models",
    "role_names": "stored_role_names",
    "role_name_matches": "matches",
    "alert_suggestions": "alert_suggestions",
    "source_status": "status_rows",
    "alerts": "alerts",
    "alert_findings": "alert_findings",
    "no_gos": "no_gos",
    "must_have_checks": "checks",
    "alert_lookups": "lookups",
    "drive_times": "drive_time_rows",
    "verdict_rejects": "verdict_rejects",
    "application_events": "events",
    "recall_places": "places",
    "recall_probes": "probes",
    "evaluations": "evaluation_rows",
    "title_shadow": "shadows",
}
"""The tab of the sheet and the list of the storage that holds its records."""

REWRITTEN = frozenset(
    {
        "review_queue",
        "shortlist",
        "in_progress",
        "sorted_out",
        "title_triage",
        "alert_suggestions",
        "source_status",
        "verdict_rejects",
    }
)
"""Tabs a run writes anew; every other tab is only appended to."""

KEYS: dict[str, str] = {
    "sources": "source_id",
    "rules": "rule_id",
    "no_gos": "no_go_id",
    "recall_places": "place_id",
}
"""Tabs whose records the user changes in place: the application's record wins."""

SHOWN = ("postings", "verdicts", "application_events", "rules", "no_gos", "sources")
"""The tabs whose counts the user compares before taking over (spec, acceptance)."""


class NotASheetError(ValueError):
    """The file is no spreadsheet file, too large, or holds none of the tabs."""


@dataclass(frozen=True)
class Workbook:
    """The records read from the file, per tab, and the rows that could not be read."""

    records: dict[str, list[BaseModel]]
    invalid: dict[str, int]

    def counts(self) -> dict[str, int]:
        return {tab: len(self.records.get(tab, [])) for tab in SHOWN}


def _text(value: Any) -> str:
    """A cell as the sheet returns it: everything as text, whole numbers without a point."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _rows(sheet: Any) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in sheet.iter_rows(values_only=True):
        if len(rows) > MAX_ROWS:
            raise NotASheetError("too many rows")
        rows.append([_text(cell) for cell in row])
    return rows


def _records(tab: str, rows: list[list[str]]) -> tuple[list[BaseModel], int]:
    if not rows:
        return [], 0
    header, records, invalid = rows[0], [], 0
    for row in rows[1:]:
        if not any(row):
            continue
        try:
            records.append(from_row(TABS[tab], header, row))
        except (ValidationError, KeyError, ValueError):
            invalid += 1
    return records, invalid


def read(data: bytes) -> Workbook:
    """The records of a downloaded Klarflux sheet."""
    if len(data) > MAX_FILE_BYTES:
        raise NotASheetError("file too large")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise NotASheetError("file too large")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as error:
        raise NotASheetError("not a spreadsheet file") from error
    try:
        found = [tab for tab in LISTS if tab in book.sheetnames]
        if "postings" not in found:
            raise NotASheetError("not a Klarflux sheet")
        records: dict[str, list[BaseModel]] = {}
        invalid: dict[str, int] = {}
        for tab in found:
            records[tab], bad = _records(tab, _rows(book[tab]))
            if bad:
                invalid[tab] = bad
        return Workbook(records, invalid)
    finally:
        book.close()


def _merged(tab: str, theirs: list[Any], mine: list[Any]) -> list[Any]:
    """One list after taking over ``theirs`` (the sheet) into ``mine`` (the application)."""
    if tab in REWRITTEN:
        return list(theirs)
    key = KEYS.get(tab)
    if key is not None:
        own = {getattr(record, key) for record in mine}
        return [*(r for r in theirs if getattr(r, key) not in own), *mine]
    return [*theirs, *(record for record in mine if record not in theirs)]


def take_over(book: Workbook, storage: HostedStorage) -> None:
    """Bring the records of the file into the user's storage."""
    for tab, theirs in book.records.items():
        name = LISTS[tab]
        setattr(storage, name, _merged(tab, theirs, getattr(storage, name)))


def held(storage: HostedStorage) -> dict[str, int]:
    """How many records of the compared tabs the application holds."""
    return {tab: len(getattr(storage, LISTS[tab])) for tab in SHOWN}
